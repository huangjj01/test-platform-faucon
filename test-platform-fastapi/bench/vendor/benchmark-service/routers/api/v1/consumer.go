package v1

import (
	"context"
	"fmt"
	"log"
	"net/http"
	"sync"
	"time"

	"github.com/IBM/sarama"
	"github.com/gin-gonic/gin"
	"github.com/pre/pre-benchmark-service-go/mongodb"
	"go.mongodb.org/mongo-driver/bson"
	"go.mongodb.org/mongo-driver/mongo"
)

// KafkaConsumerRequest 定义请求参数结构体
type KafkaConsumerRequest struct {
	Brokers []string `json:"brokers" binding:"required"` // Kafka broker地址列表
	Topic   string   `json:"topic" binding:"required"`   // Kafka topic名称
	GroupID string   `json:"groupID"`                    // 消费者组ID(可选)
}

// 全局消费者管理
var (
	consumers      = make(map[string]sarama.ConsumerGroup)
	consumersMutex sync.Mutex
)

// StartKafkaConsumerHandler HTTP接口处理函数
func StartKafkaConsumerHandler(c *gin.Context) {
	var req KafkaConsumerRequest
	if err := c.ShouldBindJSON(&req); err != nil {
		c.JSON(http.StatusBadRequest, gin.H{"error": err.Error()})
		return
	}

	// 检查是否已有消费者
	consumersMutex.Lock()
	defer consumersMutex.Unlock()

	if _, exists := consumers[req.Topic]; exists {
		c.JSON(http.StatusBadRequest, gin.H{"error": "该topic的消费者已在运行"})
		return
	}

	// 异步启动Kafka消费者
	go ConsumeKafkaAndSaveToMongo(req.Brokers, req.Topic, req.GroupID)

	c.JSON(http.StatusOK, gin.H{
		"msg":     "Kafka消费者已启动",
		"topic":   req.Topic,
		"brokers": req.Brokers,
	})
}

// StopKafkaConsumerHandler 停止消费者接口
func StopKafkaConsumerHandler(c *gin.Context) {
	topic := c.Param("topic")

	consumersMutex.Lock()
	defer consumersMutex.Unlock()

	if consumer, exists := consumers[topic]; exists {
		consumer.Close()
		delete(consumers, topic)
		c.JSON(http.StatusOK, gin.H{"msg": "消费者已停止", "topic": topic})
	} else {
		c.JSON(http.StatusNotFound, gin.H{"error": "未找到该topic的消费者"})
	}
}

// ConsumeKafkaAndSaveToMongo 消费Kafka消息并存入MongoDB
func ConsumeKafkaAndSaveToMongo(brokers []string, topic, groupID string) {
	// 设置默认消费者组ID
	if groupID == "" {
		groupID = fmt.Sprintf("mongo-consumer-%s-%d", topic, time.Now().Unix())
	}

	// 配置Kafka消费者
	config := sarama.NewConfig()
	config.Consumer.Group.Rebalance.GroupStrategies = []sarama.BalanceStrategy{
		sarama.NewBalanceStrategyRange(),
	}
	config.Consumer.Offsets.Initial = sarama.OffsetNewest
	config.Version = sarama.V2_5_0_0 // 使用适合您的Kafka版本

	// 创建消费者组
	consumerGroup, err := sarama.NewConsumerGroup(brokers, groupID, config)
	if err != nil {
		log.Printf("Error creating consumer group: %v", err)
		return
	}

	// 注册消费者到全局管理
	consumersMutex.Lock()
	consumers[topic] = consumerGroup
	consumersMutex.Unlock()

	defer func() {
		// 关闭时从全局管理移除
		consumersMutex.Lock()
		delete(consumers, topic)
		consumersMutex.Unlock()
	}()

	// 创建消费者处理器
	handler := &kafkaConsumerHandler{
		topic:      topic,
		collection: mongodb.GetCollection("mock_trade_db", "FUTURES"),
	}

	// 消费循环
	ctx := context.Background()
	for {
		// Consume方法会阻塞直到重平衡发生
		err := consumerGroup.Consume(ctx, []string{topic}, handler)
		if err != nil {
			log.Printf("Error from consumer: %v", err)
			time.Sleep(5 * time.Second)
		}
	}
}

// kafkaConsumerHandler 实现 sarama.ConsumerGroupHandler 接口
type kafkaConsumerHandler struct {
	topic      string
	collection *mongo.Collection
}

// Setup 在消费者组会话开始时调用
func (h *kafkaConsumerHandler) Setup(session sarama.ConsumerGroupSession) error {
	log.Printf("Consumer setup for topic %s, claims: %+v", h.topic, session.Claims())
	return nil
}

// Cleanup 在消费者组会话结束时调用
func (h *kafkaConsumerHandler) Cleanup(session sarama.ConsumerGroupSession) error {
	log.Printf("Consumer cleanup for topic %s", h.topic)
	return nil
}

// ConsumeClaim 处理消费消息
func (h *kafkaConsumerHandler) ConsumeClaim(
	session sarama.ConsumerGroupSession,
	claim sarama.ConsumerGroupClaim) error {

	for message := range claim.Messages() {
		// 将消息体直接存储为BSON文档
		var doc bson.M
		if err := bson.UnmarshalExtJSON(message.Value, true, &doc); err != nil {
			// 如果消息不是JSON，作为原始字符串存储
			doc = bson.M{"_raw": string(message.Value)}
			log.Printf("Message is not valid JSON, storing as raw string")
		}

		// 存入MongoDB，仅存储消息体
		_, err := h.collection.InsertOne(context.Background(), doc)
		if err != nil {
			log.Printf("Mongo insert error: %v", err)
		} else {
			log.Printf("成功消费并存储消息: topic=%s, partition=%d, offset=%d",
				message.Topic, message.Partition, message.Offset)
		}

		// 标记消息已处理
		session.MarkMessage(message, "")
	}

	return nil
}
