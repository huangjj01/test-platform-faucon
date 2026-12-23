from rest_framework import serializers

from app.models import MockApiInfo


class MockApiInfoSerializer(serializers.ModelSerializer):
    class Meta:
        model = MockApiInfo
        fields = '__all__'
