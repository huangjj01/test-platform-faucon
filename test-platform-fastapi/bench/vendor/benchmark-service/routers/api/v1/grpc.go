package v1

import (
	"context"
	"crypto/rand"
	"fmt"
	"net/http"
	"sync"
	"time"

	"github.com/google/uuid"
	"google.golang.org/grpc/credentials"

	"encoding/hex"

	"github.com/gin-gonic/gin"
	grpc_push "github.com/pre/pre-benchmark-service-go/grpc.push"
	"google.golang.org/grpc"
	"google.golang.org/grpc/metadata"
)

type GrpcSubscribeRequest struct {
	GoroutineNum int `json:"goroutine_num" binding:"required"`
}

// 定义全局任务队列和worker池
var taskQueue = make(chan struct{}, 100000) // 队列长度可调
var once sync.Once

func startWorkerPool() {
	for i := 0; i < 100000; i++ { // 1000个worker
		go func() {
			for range taskQueue {
				CreateGrpcSubscribe()
			}
		}()
	}
	fmt.Printf("所有worker已启动")
}

func GrpcSubscribeHandler(c *gin.Context) {
	once.Do(startWorkerPool) // 只启动一次worker池
	var req GrpcSubscribeRequest
	if err := c.ShouldBindJSON(&req); err != nil || req.GoroutineNum <= 0 {
		c.JSON(http.StatusBadRequest, gin.H{"error": "参数 goroutine_num 必须为正整数"})
		return
	}
	for i := 0; i < req.GoroutineNum; i++ {
		taskQueue <- struct{}{}
	}
	c.JSON(http.StatusOK, gin.H{"msg": "ok"})
}

func CreateGrpcSubscribe() {
	creds := credentials.NewClientTLSFromCert(nil, "")
	conn, err := grpc.Dial("mock-grpc-push.example.com:443", grpc.WithTransportCredentials(creds))
	if err != nil {
		fmt.Printf("grpc.Dial() 出错: %v\n", err) // 增加错误日志
		return
	}
	defer conn.Close()

	client := grpc_push.NewMessageServiceClient(conn)

	req := &grpc_push.SubscribeRequest{
		SubscribeType: 23,
		BeginStamp:    time.Now().Unix(),
		ContentType:   "json",
		Payload:       "{}",
	}
	did := generateDid()
	accessToken := generateAccessToken()
	reqid := uuid.New().String()
	md := metadata.Pairs(
		"access_token", accessToken,
		"did", did,
		"reqid", reqid,
		"trace", reqid,
		"lzone", "dc_core_r001",
		"app", "web",
		"ver", "2.0",
		"platform", "python",
	)
	// ctx := metadata.NewOutgoingContext(context.Background(), md)
	// ctx, cancel := context.WithTimeout(ctx, 5*time.Second)
	ctx := metadata.NewOutgoingContext(context.Background(), md)
	// defer cancel()

	stream, err := client.Subscribe(ctx, req)
	if err != nil {
		fmt.Printf("client.Subscribe() 出错: %v\n", err) // 增加错误日志
		return
	}
	for {
		resp, err := stream.Recv()
		if err != nil {
			fmt.Printf("stream.Recv() 出错: %v\n", err) // 增加错误日志
			break
		}
		// fmt.Printf("收到消息: eventType=%v, subscribeType=%v, contentType=%v, payload=%v, requestId=%v, epoch=%v\n",
		// resp.GetEventType(),
		// resp.GetSubscribeType(),
		// resp.GetContentType(),
		// resp.GetPayload(),
		// resp.GetRequestId(),
		// resp.GetEpoch(),
		// )
		_ = resp
	}
}

func generateAccessToken() string {
	b := make([]byte, 16) // 16字节=32位hex
	_, err := rand.Read(b)
	if err != nil {
		return "dc_core_r001.defaulttoken"
	}
	return "dc_core_r001." + hex.EncodeToString(b)
}

func generateDid() string {
	b := make([]byte, 8) // 8字节=16位hex
	_, err := rand.Read(b)
	if err != nil {
		return "defaultdid000000"
	}
	return hex.EncodeToString(b)
}
