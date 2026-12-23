package v1

import (
	"context"
	"fmt"
	"log"
	"net/http"
	"time"

	"github.com/IBM/sarama"
	"github.com/gin-gonic/gin"
	"github.com/pre/pre-benchmark-service-go/mongodb"
	"go.mongodb.org/mongo-driver/bson"
)

type KafkaConsumeRequest struct {
	Topic string `json:"topic" binding:"required"`
}

func KafkaConsumeHandler(c *gin.Context) {
	var req KafkaConsumeRequest
	if err := c.ShouldBindJSON(&req); err != nil {
		c.JSON(http.StatusBadRequest, gin.H{"error": err.Error()})
		return
	}
	go consumeKafkaAndSaveToMongo(req.Topic)
	c.JSON(http.StatusOK, gin.H{"msg": "Kafka消费已启动"})
}

func consumeKafkaAndSaveToMongo(topic string) {
	// Replace with your actual Kafka broker address, or load from config/env
	kafkaAddr := "mock-kafka-1.example.com:9092" // Example address
	brokers := []string{kafkaAddr}

	consumer, err := sarama.NewConsumer(brokers, nil)
	if err != nil {
		log.Printf("Kafka NewConsumer error: %v", err)
		return
	}
	defer consumer.Close()

	partitionList, err := consumer.Partitions(topic)
	if err != nil {
		log.Printf("Get partitions error: %v", err)
		return
	}

	collection := mongodb.GetCollection("mock_trade_db", "kafkaData")
	ctx := context.Background()

	for _, partition := range partitionList {
		pc, err := consumer.ConsumePartition(topic, partition, sarama.OffsetNewest)
		if err != nil {
			log.Printf("ConsumePartition error: %v", err)
			continue
		}
		go func(pc sarama.PartitionConsumer) {
			defer pc.Close()
			for msg := range pc.Messages() {
				fmt.Printf("收到Kafka消息: %s\n", string(msg.Value))
				var doc bson.M
				if err := bson.UnmarshalExtJSON(msg.Value, false, &doc); err != nil {
					doc = bson.M{"raw": string(msg.Value), "ts": time.Now()}
				}
				_, err = collection.InsertOne(ctx, doc)
				if err != nil {
					log.Printf("Mongo InsertOne error: %v", err)
				}
			}
		}(pc)
	}
}
