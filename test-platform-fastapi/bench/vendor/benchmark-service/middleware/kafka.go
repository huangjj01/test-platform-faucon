package middleware

import (
	"fmt"
	"log"
	"strings"
	"os"

	"github.com/IBM/sarama"
	"github.com/hashicorp/consul/api"
	// "github.com/pre/pre-benchmark-service-go/pkg/setting"
)



var producer sarama.SyncProducer

var kafka string

func init() {
	// sec, err := setting.Cfg.GetSection("kafka")
	// if err != nil {
	// 	log.Fatal(2, "Fail to get section 'kafka': %v", err)
	// }
	// brokers := sec.Key("BROKERS").String()
	// 配置 Consul 客户端
    address := os.Getenv("spring.cloud.consul.host") + ":8500"
    consulConfig := api.DefaultConfig()
    consulConfig.Address = address // 指定 Consul 的地址
	 // 创建 Consul 客户端
	 consulClient, err := api.NewClient(consulConfig)
	 if err != nil {
		 log.Fatalf("Failed to create Consul client: %v", err)
	 }

	// 从 Consul 读取配置
    configKey := "config/pre-benchmark-service-go/audit-kafka.server"
    configValue, err := getConfigFromConsul(consulClient, configKey)
    if err != nil {
        log.Fatalf("Failed to get config from Consul: %v", err)
    }
    kafka = configValue
    log.Printf("Config value from Consul: %s", kafka)
 
	// brokers := os.Getenv("brokers")

	broker_split := strings.Split(kafka, ",")
	for i := range broker_split {
		// 去除空格
		broker_split[i] = strings.TrimSpace(broker_split[i])
	}
	// 连接kafka
	config := sarama.NewConfig()
	config.Producer.RequiredAcks = sarama.WaitForLocal
	config.Producer.Retry.Max = 5
	config.Producer.Return.Successes = true
	var err1 error
	producer, err1 = sarama.NewSyncProducer(broker_split, config)
	if err1 != nil {
		fmt.Printf("init producer failed -> %v \n", err1)
		panic(err1)
	}
	fmt.Println("producer init success")
}

// func ProduceMsg(msg string, topic string, key string) {
// 	if key != "" {
// 		msgX := &sarama.ProducerMessage{
// 			Topic: topic,
// 			Key:   sarama.StringEncoder(key),
// 			Value: sarama.StringEncoder(msg),
// 		}
// 		_, _, err := producer.SendMessage(msgX)
// 		if err != nil {
// 			fmt.Printf("send msg error:%s \n", err)
// 		}
// 	} else {
// 		msgX := &sarama.ProducerMessage{
// 			Topic: topic,
// 			Value: sarama.StringEncoder(msg),
// 		}
// 		_, _, err := producer.SendMessage(msgX)
// 		if err != nil {
// 			fmt.Printf("send msg error:%s \n", err)
// 		}
// 	}
// }

// ProduceMsgH 向Kafka主题发送消息，并支持自定义消息头
// 参数:
//   - msg: 消息内容
//   - topic: Kafka主题
//   - key: 消息键
//   - headers: 消息头
func ProduceMsgH(msg string, topic string, key string, headers map[string]string) {
	// 将传递的 Headers 转换为 Sarama 的 RecordHeader 类型的切片
	if headers == nil {
        headers = make(map[string]string) // 初始化为空的map，以避免写入nil map时的panic
    }
	var recordHeaders []sarama.RecordHeader
	for key, value := range headers {
		header := sarama.RecordHeader{
			Key:   []byte(key),
			Value: []byte(value),
		}
		recordHeaders = append(recordHeaders, header)
	}
	if key != "" {
		msgX := &sarama.ProducerMessage{
			Topic: topic,
			Key:   sarama.StringEncoder(key),
			Value: sarama.StringEncoder(msg),
			Headers: recordHeaders,
		}
		_, _, err := producer.SendMessage(msgX)
		if err != nil {
			fmt.Printf("send msg error:%s \n", err)
		}
	} else {
		msgX := &sarama.ProducerMessage{
			Topic: topic,
			Value: sarama.StringEncoder(msg),
			Headers: recordHeaders,
		}
		_, _, err := producer.SendMessage(msgX)
		if err != nil {
			fmt.Printf("send msg error:%s \n", err)
		}
	}
}


// 从 Consul 读取配置
func getConfigFromConsul(consulClient *api.Client, key string) (string, error) {
    kv := consulClient.KV()
    pair, _, err := kv.Get(key, nil)
    if err != nil {
        return "", err
    }
    if pair == nil {
        return "", nil
    }
    return string(pair.Value), nil
}