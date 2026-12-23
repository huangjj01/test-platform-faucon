from rest_framework import serializers

from app.models import BenchmarkBusinessCfg, BenchmarkTesting, BenchmarkWorker


class BenchmarkTestingSerializer(serializers.ModelSerializer):
    class Meta:
        model = BenchmarkTesting
        fields = '__all__'


class BenchmarkBusinessCfgSerializer(serializers.ModelSerializer):
    class Meta:
        model = BenchmarkBusinessCfg
        fields = '__all__'


class BenchmarkWorkerSerializer(serializers.ModelSerializer):
    class Meta:
        model = BenchmarkWorker
        fields = '__all__'
