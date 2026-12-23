"""独立单会话网关，Redis 记录关联和待发布回报。"""
import json
import os
import signal
import threading
import time
import redis
from confluent_kafka import Consumer, Producer
from initiator import Application, connect, fields, send, uid

from consul_registration import registration
import fixin
from kafka_config import config_center, kafka_route, ready_key
from quickfix import StringField
external = os.getenv("FIX_PROFILE") == "fixin"
orders_enabled = not external or os.getenv("FIX_SEND_ORDERS") == "1"
namespace = "fixin" if external else "dma"
if config_center() in ("consul", "nacos"):
    config = kafka_route(namespace)
else:
    config = dict(session=os.environ['FIX_SESSION_ID'], bootstrap=os.environ['KAFKA_BOOTSTRAP'],
                  request_topic=namespace + '.order.request', report_topic=namespace + '.order.report')
session_id = config['session']
broker = config['bootstrap']
request_topic = config['request_topic']
report_topic = config['report_topic']
status_key = (ready_key(config) if config_center() in ("consul", "nacos")
              else f"{namespace}:{session_id}:consumer-ready")
db = redis.Redis(host=os.environ['REDIS_HOST'], decode_responses=True, socket_timeout=3)
prefix = namespace + ':' + session_id + ':'
outbox = prefix + 'outbox'
stop = threading.Event()
ready = threading.Event()
kafka_assigned = threading.Event()


def emit(topic, event):
    topic = report_topic if topic == "dma.order.report" else topic.replace("dma.", namespace+".", 1)
    event.update(session_id=session_id, event_id=uid())
    db.rpush(outbox, json.dumps([topic, event]))


def kind(tags):
    if tags['35'] in ('3','j'):
        return 'SESSION_REJECT' if tags['35']=='3' else 'BUSINESS_REJECT'
    if tags['35'] == '9': 
        return 'CANCEL_REJECT' if tags.get('434') == '1' else 'REPLACE_REJECT'
    return {'1':'ER_PARTIAL_FILL','2':'ER_FILL','0':'ER_NEW','5':'ER_REPLACED','4':'ER_CANCELED','8':'ER_REJECTED',
            'A':'ER_PENDING_NEW','6':'ER_PENDING_CANCEL','E':'ER_PENDING_REPLACE',
            'C':'ER_EXPIRED','F':'ER_FILL' if tags.get('39') == '2' else 'ER_PARTIAL_FILL'
            }.get(tags.get('150'), 'UNKNOWN')


class Gateway(Application):
    def __init__(self):
        super().__init__()
        self.quota = fixin.Quota()

    def toAdmin(self, message, session):
        if external and fields(message).get('35') == '0':
            print('TX HEARTBEAT', fields(message).get('34'))
        if external and fields(message).get('35') == 'A':
            print('TX LOGON', fields(message).get('34'))
            if db.get(prefix+'last-login') != fixin.trading_day():
                message.setField(StringField(141,'Y'))

    def fromAdmin(self, message, session):
        if not external:
            return
        tags = fields(message)
        if tags['35'] == 'A':
            self.quota.update(tags.get('9300'))
            print('RX LOGON',tags.get('34'),'108',tags.get('108'),'9300',self.quota.config)
        elif tags['35'] == '0':
            print('RX HEARTBEAT',tags.get('34'))
        elif tags['35'] == '3':
            self.fromApp(message,session)
        elif tags['35'] == '5':
            print('LOGOUT',tags.get('58',''))

    def toApp(self, message, session):
        if external:
            tags = fields(message)
            if '11' in tags:
                db.set(prefix+'seq:'+tags['34'],tags['11'],ex=86400)

    def onLogon(self, session):
        if external:
            db.set(prefix+'last-login',fixin.trading_day())
            emit('dma.gateway.event',dict(event_type='SESSION_RATE_LIMIT',config=self.quota.config))

        emit('dma.gateway.event', dict(event_type='LOGON'))
        ready.set()
        if external:
            open("/tmp/fix-logged-on","w").close()
        print('LOGON', session)

    def onLogout(self, session):
        ready.clear()
        db.delete(status_key)
        if external and os.path.exists("/tmp/fix-logged-on"):
            os.unlink("/tmp/fix-logged-on")
        emit('dma.gateway.event', dict(event_type='LOGOUT'))

    def fromApp(self, message, session):
        tags = fields(message)
        cl = tags.get('11') or tags.get('379') or db.get(prefix+'seq:'+tags.get('45',''))
        ref = db.get(prefix+'cl:'+(cl or '')) or db.get(prefix+'order:'+tags.get('37',''))
        if not ref and tags.get('41'):
            ref = db.get(prefix+'cl:'+tags['41'])
        meta = json.loads(ref) if ref else {}
        if ref and tags.get('37') and tags['35']=='8':
            db.set(prefix+'order:'+tags['37'], ref)
        event = dict(**meta, tags=tags, event_type=kind(tags))
        if external and tags['35']=='8' and tags.get('17'):
            # 原子入队并按 ExecID 去重，重连后仍保留七天。
            event.update(session_id=session_id,event_id=uid())
            db.eval("if redis.call('SET',KEYS[1],1,'NX','EX',604800) then return redis.call('RPUSH',KEYS[2],ARGV[1]) end", 2,
                    prefix+'exec:'+tags['17'],outbox,json.dumps([report_topic,event]))
        else:
            emit('dma.order.report',event)
        print(kind(tags), tags.get('34'))


def dispatch(data, app):
    tags = data['tags']
    meta = {k:data[k] for k in ('request_id','order_key','source')}
    if data['session_id'] != session_id or tags['35'] not in ('D','F','G') or not tags['11']:
        raise ValueError('invalid target or order')
    if any(not k.isdigit() or int(k) in (8,9,10,34,49,52,56) or not isinstance(v,str) or '\x01' in v
           for k,v in tags.items()):
        raise ValueError('invalid FIX field')
    if data.get('expires_at', time.time()+1) <= time.time():
        raise ValueError('expired')
    if external:
        if not orders_enabled or not ready.is_set() or 'expires_at' not in data:
            raise ValueError('FixIn 发送关闭、未登录或缺有效期')
        tags = fixin.normalize(tags, app.dictionary)
        app.quota.take(tags['35'])
        if not db.set(prefix+'unique:'+fixin.trading_day()+':'+tags['11'],1,nx=True,ex=172800):
            raise ValueError('当日重复 ClOrdID')
    key = prefix+'req:' +meta['request_id']
    # 不确定发送是否成功时保留标记，避免 Kafka 重投导致重复下单。
    if not db.set(key, 'SENDING', nx=True):
        emit('dma.gateway.event',dict(**meta,event_type='DUPLICATE',state=db.get(key)))
        return
    db.set(prefix+'cl:'+tags['11'], json.dumps(meta))
    send(tags, app.session)
    db.set(key, 'SENT')


def run(app):
    producer = Producer({'bootstrap.servers':broker,'enable.idempotence':True,'message.timeout.ms':5000})
    consumer = Consumer({'bootstrap.servers':broker,'group.id':'fix-'+session_id,
                         'auto.offset.reset':'earliest','enable.auto.commit':False})
    if orders_enabled:
        consumer.subscribe([request_topic])
        print(f'Kafka order subscription {request_topic}, session {session_id}', flush=True)
    next_status = 0
    try:
        while not stop.is_set():
            if time.monotonic() >= next_status:
                if orders_enabled and ready.is_set() and consumer.assignment():
                    kafka_assigned.set()
                    db.set(status_key, '1', ex=12)
                else:
                    kafka_assigned.clear()
                    db.delete(status_key)
                next_status = time.monotonic() + 2
            item = db.lindex(outbox,0)
            if item:
                topic, event = json.loads(item)
                ack = []
                producer.produce(topic,key=event.get('order_key',session_id),value=json.dumps(event),
                                 on_delivery=lambda err,msg: ack.append(err))
                if not producer.flush(6) and ack == [None]:
                    db.lpop(outbox)
                continue
            if not ready.wait(0.2):
                continue
            if not orders_enabled:
                stop.wait(0.2)
                continue
            msg = consumer.poll(0.1)
            if not msg or msg.error():
                continue
            try:
                data = None
                data = json.loads(msg.value())
                dispatch(data, app)
            except (ValueError, KeyError, TypeError, AttributeError) as exc:
                emit('dma.order.dlq',dict(offset=msg.offset(),error=str(exc)))
                if isinstance(data, dict) and all(k in data for k in ('request_id', 'order_key')):
                    emit('dma.order.report',dict(request_id=data['request_id'], order_key=data['order_key'],
                         event_type='GATEWAY_REJECT', tags={'35':'j','58':str(exc)}))
            consumer.commit(message=msg,asynchronous=False)
    finally:
        consumer.close()
        db.delete(status_key)


if __name__ == '__main__':
    for sig in (signal.SIGINT,signal.SIGTERM):
        signal.signal(sig,lambda *_:stop.set())
    if external:
        while not stop.is_set():
            try:
                dictionary = fixin.check_config(os.environ)
                break
            except (ValueError, OSError) as exc:
                print("WAITING_CONFIG", exc)
                stop.wait(60)
        if stop.is_set():
            raise SystemExit()
    app = Gateway()
    app.dictionary = dictionary if external else None
    def gateway_healthy():
        return ready.is_set() and (not orders_enabled or kafka_assigned.is_set())

    with registration("fix-gw-fixin" if external else "fix-gw-service", gateway_healthy), connect(app):
        run(app)
