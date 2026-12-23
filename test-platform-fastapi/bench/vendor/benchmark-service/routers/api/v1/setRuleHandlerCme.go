package v1

import (
    "context"
    "net/http"
    "time"

    "github.com/gin-gonic/gin"
    "google.golang.org/grpc"
    order_admin "github.com/pre/pre-benchmark-service-go/order" // 替换为实际的包路径

)

const grpcAddr = "your_grpc_server:443" // 替换为实际 gRPC 服务地址

func getGrpcClient() (order_admin.OrderAdminServiceClient, *grpc.ClientConn, error) {
    conn, err := grpc.Dial("10.70.2.187:50051",  grpc.WithInsecure())
    if err != nil {
        return nil, nil, err
    }
    client := order_admin.NewOrderAdminServiceClient(conn)
    return client, conn, nil
}

// SetRiskRuleHandler 设置风控规则
func SetRiskRuleHandler(c *gin.Context) {
    var req order_admin.SetRiskRuleRequest
    if err := c.ShouldBindJSON(&req); err != nil {
        c.JSON(http.StatusBadRequest, gin.H{"error": err.Error()})
        return
    }

    client, conn, err := getGrpcClient()
    if err != nil {
        c.JSON(http.StatusInternalServerError, gin.H{"error": err.Error()})
        return
    }
    defer conn.Close()

    ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
    defer cancel()

    resp, err := client.SetRiskRule(ctx, &req)
    if err != nil {
        c.JSON(http.StatusInternalServerError, gin.H{"error": err.Error()})
        return
    }
    c.JSON(http.StatusOK, resp)
}

// GetRiskRuleHandler 获取风控规则
func GetRiskRuleHandler(c *gin.Context) {
    var req order_admin.GetRiskRuleRequest
    if err := c.ShouldBindJSON(&req); err != nil {
        c.JSON(http.StatusBadRequest, gin.H{"error": err.Error()})
        return
    }

    client, conn, err := getGrpcClient()
    if err != nil {
        c.JSON(http.StatusInternalServerError, gin.H{"error": err.Error()})
        return
    }
    defer conn.Close()

    ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
    defer cancel()

    resp, err := client.GetRiskRule(ctx, &req)
    if err != nil {
        c.JSON(http.StatusInternalServerError, gin.H{"error": err.Error()})
        return
    }
    c.JSON(http.StatusOK, resp)
}