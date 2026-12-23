package routers

import (
    "github.com/gin-gonic/gin"
    "github.com/pre/pre-benchmark-service-go/pkg/setting"
    v1 "github.com/pre/pre-benchmark-service-go/routers/api/v1"
    // "github.com/prometheus/client_golang/prometheus"
    // "github.com/prometheus/client_golang/prometheus/promhttp"
    "net/http"
)

/*
var (
    httpRequestsTotal = prometheus.NewCounterVec(
        prometheus.CounterOpts{
            Name: "http_requests_total",
            Help: "Number of HTTP requests.",
        },
        []string{"method", "path", "status"},
    )
    requestDuration = prometheus.NewHistogramVec(
        prometheus.HistogramOpts{
            Name:    "http_request_duration_seconds",
            Help:    "Duration of HTTP requests.",
            Buckets: []float64{0.001, 0.01, 0.1, 1, 10},
        },
        []string{"method", "path", "status"},
    )
)

func init() {
    prometheus.MustRegister(httpRequestsTotal)
    prometheus.MustRegister(requestDuration)
}

func prometheusMiddleware() gin.HandlerFunc {
    return func(c *gin.Context) {
        path := c.Request.URL.Path
        method := c.Request.Method

        timer := prometheus.NewTimer(prometheus.ObserverFunc(func(v float64) {
            status := strconv.Itoa(c.Writer.Status())
            requestDuration.WithLabelValues(method, path, status).Observe(v)
        }))
        defer timer.ObserveDuration()

        c.Next()

        status := strconv.Itoa(c.Writer.Status())
        httpRequestsTotal.WithLabelValues(method, path, status).Inc()
    }
}
*/

func InitRouter() *gin.Engine {
    r := gin.New()

    r.Use(gin.Logger())

    r.Use(gin.Recovery())

    gin.SetMode(setting.RunMode)

    apiv1 := r.Group("/api/v1")
    apiv2 := r.Group("/rpc")
    {
        //新建标签
        apiv1.POST("/sendMsg", v1.SendMsgTo)
        //新建标签
        apiv1.POST("/sendStop", v1.SendStop)
        apiv1.POST("/insertData", v1.InsertData)
        apiv1.POST("/createFlinkrecon", v1.CreateFlinkrecon)
        apiv1.POST("/insertMongoCol", v1.InsertMongoDataHandler)
        apiv1.POST("/createIndexesOnCollections", v1.CreateIndexesOnCollections)
        apiv1.POST("/insertMysqlDatas", v1.InsertMysqlDatas)
        apiv1.POST("/createGrpcPush", v1.GrpcSubscribeHandler)
        apiv1.POST("/cmeOrderGrpc", v1.SubscribeOrderChangeStreamHandler)
        apiv2.GET("/token/getTokenCache", v1.GetCacheHandler)
		apiv1.POST("/loopPush", v1.LoopPushHandler)
        apiv1.POST("/stopLoopPush", v1.StopLoopPushHandler)
        apiv1.POST("/risk/set", v1.SetRiskRuleHandler)
        apiv1.POST("/risk/get", v1.GetRiskRuleHandler)
        apiv1.POST("/kafka/consume", v1.KafkaConsumeHandler)
        apiv1.POST("/startconsume", v1.StartKafkaConsumerHandler)
        apiv1.POST("/stopconsume", v1.StopKafkaConsumerHandler)
    }
    r.GET("/health", func(c *gin.Context) {
        c.String(http.StatusOK, "OK")
    })
    // r.GET("/prometheus", gin.WrapH(promhttp.Handler()))

    return r
}