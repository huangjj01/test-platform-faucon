package v1

import (
    "bytes"
    "encoding/json"
    "fmt"
    "net/http"
    "sync"
    "time"

    "github.com/gin-gonic/gin"
)

var (
    stopChan    chan struct{}
    loopWg      sync.WaitGroup
    loopRunning bool
    loopMutex   sync.Mutex
)

type LoopPushRequest struct {
    Start bool `json:"start"` // true: 启动所有循环
}

func LoopPushHandler(c *gin.Context) {
    var req LoopPushRequest
    if err := c.ShouldBindJSON(&req); err != nil || !req.Start {
        c.JSON(http.StatusBadRequest, gin.H{"error": "参数错误"})
        return
    }

    loopMutex.Lock()
    if loopRunning {
        loopMutex.Unlock()
        c.JSON(http.StatusOK, gin.H{"msg": "循环已在运行"})
        return
    }
    stopChan = make(chan struct{})
    loopRunning = true
    loopMutex.Unlock()

    for i := 1; i <= 100; i++ {
        userId := int64(123456789000 + i)
        loopWg.Add(1)
        go func(uid int64) {
            defer loopWg.Done()
            for {
                select {
                case <-stopChan:
                    return
                default:
                    pushBody := map[string]interface{}{
                        "header": map[string]interface{}{
                            "eventType":    2048,
                            "contentType":  "",
                            "userId":       uid,
                            "slot":         0,
                            "requestId":    "2138234895823895438949238947",
                            "epoch":        0,
                            "traceId":      fmt.Sprintf("%d-%d", uid, time.Now().UnixNano()),
                            "subcribeType": 23,
                            "accountId":    "co131572d01",
                            "dataType":     "",
                        },
                        "body": map[string]interface{}{
                            "payload": "",
                        },
                    }
                    bodyBytes, _ := json.Marshal(pushBody)
                    httpReq, _ := http.NewRequest("POST", "http://10.70.113.151:8789/grpc-push/message/push", bytes.NewReader(bodyBytes))
                    httpReq.Header.Set("Msg-Subject", fmt.Sprintf("grpc-push-%d", uid))
                    httpReq.Header.Set("X-WF-User-Id", fmt.Sprintf("%d", uid))
                    httpReq.Header.Set("Content-Type", "application/json")

                    resp, err := http.DefaultClient.Do(httpReq)
                    if err != nil {
                        fmt.Printf("userId=%d 外部接口请求失败: %v\n", uid, err)
                    } else {
                        resp.Body.Close()
                    }
                    time.Sleep(500 * time.Millisecond)
                }
            }
        }(userId)
    }

    c.JSON(http.StatusOK, gin.H{"msg": "所有循环已启动"})
}

func StopLoopPushHandler(c *gin.Context) {
    loopMutex.Lock()
    if !loopRunning {
        loopMutex.Unlock()
        c.JSON(http.StatusOK, gin.H{"msg": "没有循环在运行"})
        return
    }
    close(stopChan)
    loopRunning = false
    loopMutex.Unlock()
    loopWg.Wait()
    c.JSON(http.StatusOK, gin.H{"msg": "所有循环已停止"})
}