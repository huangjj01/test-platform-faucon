"""用例序列化。steps / assertions 不走模型字段，而是在 to_representation 里现查关联行，
这样旧用例（只有用例头）和新的多步骤用例对前端是同一种结构。
kind=chain 表示多于一步。
"""

from rest_framework import serializers

from app.auto_api.repository import serialize_case_assertions, serialize_case_steps
from app.models import AutoApiInfo, AutoApiRun


class AutoApiInfoSerializer(serializers.ModelSerializer):
    class Meta:
        model = AutoApiInfo
        fields = '__all__'

    def to_representation(self, instance):
        data = super().to_representation(instance)
        steps = serialize_case_steps(instance)
        data['steps'] = steps
        data['step_count'] = len(steps)
        data['kind'] = 'chain' if len(steps) > 1 else 'single'
        data['assertions'] = steps[0]['assertions'] if steps else serialize_case_assertions(instance)
        if steps:
            data['host'] = steps[0].get('host') or data.get('host')
            data['uri'] = steps[0].get('uri') or data.get('uri')
            data['method'] = steps[0].get('method') or data.get('method')
        return data


class AutoApiRunSerializer(serializers.ModelSerializer):
    class Meta:
        model = AutoApiRun
        fields = '__all__'
