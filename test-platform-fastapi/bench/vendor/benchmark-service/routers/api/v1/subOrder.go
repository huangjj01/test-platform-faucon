package v1

import (
	"context"
	"fmt"
	"log"
	"net/http"
	"sync"
	"time"

	"github.com/gin-gonic/gin"
	"github.com/pre/pre-benchmark-service-go/mongodb"
	order_admin "github.com/pre/pre-benchmark-service-go/order"
	"go.mongodb.org/mongo-driver/bson"
	"google.golang.org/grpc"
)

// SubscribeRequest 定义请求结构体
type SubscribeRequest struct {
	SeqID uint64 `json:"seqID" binding:"required"`
}

var (
	latestSeqID uint64
	seqIDMutex  sync.Mutex
)

func SubscribeOrderChangeStreamHandler(c *gin.Context) {
	var req SubscribeRequest
	if err := c.ShouldBindJSON(&req); err != nil {
		c.JSON(http.StatusBadRequest, gin.H{"error": "请求参数错误: " + err.Error()})
		return
	}

	seqIDMutex.Lock()
	latestSeqID = req.SeqID // 初始化seqID
	seqIDMutex.Unlock()

	go SubscribeOrderChangeStreamAndSaveToMongo()
}

func SubscribeOrderChangeStreamAndSaveToMongo() {
	for {
		seqIDMutex.Lock()
		seqID := latestSeqID
		seqIDMutex.Unlock()

		conn, err := grpc.Dial("10.70.2.187:50051", grpc.WithInsecure())
		if err != nil {
			log.Printf("grpc.Dial error: %v", err)
			time.Sleep(5 * time.Second)
			continue
		}
		loc, _ := time.LoadLocation("America/New_York")
		now := time.Now().In(loc)
		cutoff := time.Date(now.Year(), now.Month(), now.Day(), 17, 10, 0, 0, loc)
		versionTime := now
		if now.After(cutoff) {
			versionTime = versionTime.AddDate(0, 0, 1)
		}
		version := versionTime.Format("20060102")

		client := order_admin.NewOrderAdminServiceClient(conn)
		req := &order_admin.SubscribeOrderChangeStreamRequest{
			SeqID:   seqID,
			Version: version,
		}
		ctx := context.Background()
		stream, err := client.SubscribeOrderChangeStream(ctx, req)
		if err != nil {
			log.Printf("SubscribeOrderChangeStream error: %v", err)
			conn.Close()
			time.Sleep(5 * time.Second)
			continue
		}

		collection := mongodb.GetCollection("mock_trade_db", "cmeOrder")

		// 2. 循环接收并存储
		for {
			resp, err := stream.Recv()
			if err != nil {
				log.Printf("stream.Recv() error: %v", err)
				break // 跳出内层循环，外层重连
			}
			// 只处理 targetcompid 为 testCli 的消息
			if resp.SourceSessionID == nil || resp.SourceSessionID.TargetCompID != "testCli" {
				continue
			}
			// 更新最新seqID
			seqIDMutex.Lock()
			latestSeqID = resp.SeqID
			seqIDMutex.Unlock()

			bsonData, err := bson.Marshal(resp)
			if err != nil {
				log.Printf("bson.Marshal error: %v", err)
				continue
			}
			var doc bson.M
			if err := bson.Unmarshal(bsonData, &doc); err != nil {
				log.Printf("bson.Unmarshal error: %v", err)
				continue
			}
			_, err = collection.InsertOne(context.TODO(), doc)
			if err != nil {
				log.Printf("InsertOne error: %v", err)
			} else {
				fmt.Println("订阅内容已存入mongo")
			}
		}
		conn.Close()
		time.Sleep(5 * time.Second) // 断开后等待再重连
	}
}
