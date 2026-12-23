set -e
for topic in dma.order.request dma.order.report dma.gateway.event dma.order.dlq; do
kubectl --context docker-desktop -n dma-test exec deploy/kafka -- /opt/kafka/bin/kafka-topics.sh --bootstrap-server localhost:9092 --create --if-not-exists --topic "$topic" --partitions 1 --replication-factor 1
done
