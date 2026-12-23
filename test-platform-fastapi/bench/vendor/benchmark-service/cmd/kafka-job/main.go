// kafka-job is the finite Kafka producer used by Kubernetes benchmark Jobs.
// It keeps the original HTTP Agent untouched and exits after the requested
// number of messages have been sent.
package main

import (
	"encoding/json"
	"fmt"
	"os"
	"strconv"
	"strings"
	"sync"
	"sync/atomic"
	"time"

	"github.com/IBM/sarama"
	"github.com/google/uuid"
)

type result struct {
	Status string `json:"status"`
	Sent   int64  `json:"sent"`
	Failed int64  `json:"failed"`
	Error  string `json:"error,omitempty"`
}

func envString(key string) string { return strings.TrimSpace(os.Getenv(key)) }

func envInt(key string, fallback int) int {
	value, err := strconv.Atoi(envString(key))
	if err != nil || value < 0 {
		return fallback
	}
	return value
}

func main() {
	brokers := split(envString("KAFKA_BROKERS"))
	topic := envString("KAFKA_TOPIC")
	if len(brokers) == 0 || topic == "" {
		writeResult(result{Status: "failed", Error: "KAFKA_BROKERS and KAFKA_TOPIC are required"})
		os.Exit(2)
	}

	producer, err := newProducer(brokers)
	if err != nil {
		writeResult(result{Status: "failed", Error: err.Error()})
		os.Exit(1)
	}
	defer producer.Close()

	count := envInt("KAFKA_COUNT", 1)
	threads := envInt("KAFKA_THREADS", 1)
	if threads < 1 {
		threads = 1
	}
	delay := time.Duration(envInt("KAFKA_DELAY_MS", 0)) * time.Millisecond
	duration := time.Duration(envInt("KAFKA_DURATION_SECONDS", 0)) * time.Second
	headers := parseHeaders(envString("KAFKA_HEADERS_JSON"))
	message := envString("KAFKA_MESSAGE")
	key := envString("KAFKA_KEY")

	var sent int64
	var failed int64
	var firstError string
	var errorOnce sync.Once
	var wg sync.WaitGroup
	stop := make(chan struct{})
	if count == 0 && duration > 0 {
		timer := time.AfterFunc(duration, func() { close(stop) })
		defer timer.Stop()
	}

	for worker := 0; worker < threads; worker++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			for index := 0; count == 0 || index < count; index++ {
				select {
				case <-stop:
					return
				default:
				}
				body := strings.ReplaceAll(message, "{{UUID}}", uuid.NewString())
				msg := &sarama.ProducerMessage{
					Topic: topic,
					Value: sarama.StringEncoder(body),
				}
				if key != "" {
					msg.Key = sarama.StringEncoder(key)
				}
				for headerKey, headerValue := range headers {
					msg.Headers = append(msg.Headers, sarama.RecordHeader{
						Key: []byte(headerKey), Value: []byte(headerValue),
					})
				}
				if _, _, sendErr := producer.SendMessage(msg); sendErr != nil {
					atomic.AddInt64(&failed, 1)
					errorOnce.Do(func() { firstError = sendErr.Error() })
				} else {
					atomic.AddInt64(&sent, 1)
				}
				if delay > 0 {
					time.Sleep(delay)
				}
			}
		}()
	}
	wg.Wait()

	status := "finished"
	if failed > 0 {
		status = "failed"
	}
	writeResult(result{Status: status, Sent: sent, Failed: failed, Error: firstError})
	if failed > 0 {
		os.Exit(1)
	}
}

func split(value string) []string {
	parts := strings.Split(value, ",")
	result := make([]string, 0, len(parts))
	for _, part := range parts {
		if strings.TrimSpace(part) != "" {
			result = append(result, strings.TrimSpace(part))
		}
	}
	return result
}

func parseHeaders(value string) map[string]string {
	result := map[string]string{}
	if value == "" {
		return result
	}
	if err := json.Unmarshal([]byte(value), &result); err != nil {
		return map[string]string{}
	}
	return result
}

func newProducer(brokers []string) (sarama.SyncProducer, error) {
	config := sarama.NewConfig()
	config.Producer.RequiredAcks = sarama.WaitForLocal
	config.Producer.Retry.Max = 5
	config.Producer.Return.Successes = true
	return sarama.NewSyncProducer(brokers, config)
}

func writeResult(value result) {
	encoded, err := json.Marshal(value)
	if err != nil {
		fmt.Printf("{\"status\":\"failed\",\"error\":\"%s\"}\n", err.Error())
		return
	}
	fmt.Println(string(encoded))
}
