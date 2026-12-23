"""Copy signed Consul DMA routes into Nacos without changing signatures."""
import json
import os
from urllib.request import urlopen

from app.common.nacos_sdk import NacosClient

KEYS = {
    'dma/kafka/active': 'dma.kafka.active',
    'dma/kafka/routes/fixin': 'dma.kafka.route.fixin.json',
    'dma/kafka/routes/dma': 'dma.kafka.route.dma.json',
}


def main():
    consul = os.environ['CONSUL_HTTP_ADDR'].rstrip('/')
    client = NacosClient()
    for key, data_id in KEYS.items():
        with urlopen(f'{consul}/v1/kv/{key}?raw', timeout=5) as response:
            content = response.read().decode('utf-8')
        json.loads(content)
        client.publish_config(data_id, content)
        print(f'published {data_id}')


if __name__ == '__main__':
    main()
