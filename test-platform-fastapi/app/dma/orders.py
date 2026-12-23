from uuid import uuid4
from datetime import datetime, timezone


def uid():
    return uuid4().hex[:20]


def now():
    return datetime.now(timezone.utc).strftime("%Y%m%d-%H:%M:%S.%f")[:-3]



from .plan import business_tags


def build(step, order, variables, target=None):
    action = step['action']
    fields = business_tags(step)
    target = target or {}
    defaults = business_tags({'tags': target.get('defaults', {}).get(action, {})})
    if action == 'cancel':
        inherited = ('1', '54', '55') if target.get('prefix') == 'fixin' else ('38', '54', '55')
        payload = {tag: order[tag] for tag in inherited if tag in order}
        payload.update(defaults)
        payload.update(fields)
    else:
        order.update(defaults)
        order.update(fields)
        order.setdefault('40', '2')
        payload = dict(order)

    variables['$previous'] = variables.get('$request')
    variables['$request'] = uid()
    payload.update({'35': {'place': 'D', 'replace': 'G', 'cancel': 'F'}[action],
                    '11': variables['$request'], '60': now()})
    if action != 'place':
        payload['41'] = variables['$previous']
    return payload
