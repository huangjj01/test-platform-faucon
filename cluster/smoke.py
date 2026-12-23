import json
from app.dma.worker import Kafka,execute
bus=Kafka()
case=json.load(open('tests/case-demo.json'))[0]
case['id']=0
result=execute(case,bus)
print(result)
assert result['passed']
