package v1

import (
	"encoding/json"
	"fmt"
	"net/http"

	"github.com/gin-gonic/gin"
	"github.com/pre/pre-benchmark-service-go/mongodb" // 替换为你的项目路径
	"go.mongodb.org/mongo-driver/mongo"
)

type CreateFlinkreconRequest struct {
	Flinkrecon  mongodb.Flinkrecon `json:"flinkrecon"`
	ThreadCount int                `json:"threadCount"`
	LoopCount   int                `json:"loopCount"`
}

type InsertMongoDataRequest struct{
	ThreadCount int                `json:"threadCount"`
	LoopCount   int                `json:"loopCount"`
	Collection  string             `json:"collection"`
	DbName  string                 `json:"dbName"`
	Document json.RawMessage       `json:"document"` // 直接接收 JSON 数据
}

type CreateIndexesOnCollectionsReq struct{
	ThreadCount int                `json:"threadCount"`
	Collection  string             `json:"collection"`
	DbName  string                 `json:"dbName"`
	Indexes       []mongo.IndexModel `json:"indexes"`
}
// col *mongo.Collection

var (
	Col *mongo.Collection
)

func CreateIndexesOnCollections(c *gin.Context){
	var req CreateIndexesOnCollectionsReq
	if err := c.ShouldBindJSON(&req); err!= nil {
		c.JSON(http.StatusBadRequest, gin.H{"error": err.Error()})
		return
	}
	for i := 0; i < req.ThreadCount; i++ {
		collectionName := fmt.Sprintf("%s_%d", req.Collection, i)
			// 获取指定数据库和集合的句柄
		Col = mongodb.GetCollection(req.DbName, collectionName)
		mongodb.CreateIndexesOnCollections(Col, req.Indexes)
	}
}



// InsertMongoDataHandler 处理插入MongoDB数据的请求
func InsertMongoDataHandler(c *gin.Context) {
	// 声明一个 InsertMongoDataRequest 类型的变量 req，用于存储从请求中解析出的数据
	var req InsertMongoDataRequest
	// 使用 ShouldBindJSON 方法将请求中的 JSON 数据绑定到 req 变量上，如果绑定失败则返回错误信息
	if err := c.ShouldBindJSON(&req); err != nil {
		// 如果绑定失败，返回一个包含错误信息的 JSON 响应，状态码为 400（Bad Request）
		c.JSON(http.StatusBadRequest, gin.H{"error": err.Error()})
		return
	}

	// 判断请求中的 ThreadCount 是否等于 1024
	if req.ThreadCount == 1024 {
		// 如果 ThreadCount 等于 1024，则循环创建 1024 个集合，并在每个集合中插入数据
		for i := 0; i < req.ThreadCount; i++ {
			// 使用 fmt.Sprintf 函数生成集合名称，格式为 "collectionName_i"
			collectionName := fmt.Sprintf("%s_%d", req.Collection, i)
			// 获取指定数据库和集合的句柄
			Col = mongodb.GetCollection(req.DbName, collectionName)
			// 启动一个 goroutine，异步执行 InsertMongoData 函数，插入数据
			go InsertMongoData(Col, req.LoopCount, req.Document)
		}
	} else {
		// 如果 ThreadCount 不等于 1024，则获取指定数据库和集合的句柄
		Col = mongodb.GetCollection(req.DbName, req.Collection)
		// 循环启动 req.ThreadCount 个 goroutine，异步执行 InsertMongoData 函数，插入数据
		for i := 0; i < req.ThreadCount; i++ {
			go InsertMongoData(Col, req.LoopCount, req.Document)
		}
	}
}

func InsertMongoData(Col *mongo.Collection, loopCount int, document json.RawMessage) {
    for i :=0; i < loopCount; i++ {
		mongodb.InsertDocument(Col, document)
	}
}








func CreateFlinkrecon(c *gin.Context) {
	var req CreateFlinkreconRequest
	if err := c.ShouldBindJSON(&req); err != nil {
		c.JSON(http.StatusBadRequest, gin.H{"error": err.Error()})
		return
	}
	threadCount := req.ThreadCount
	loopCount := req.LoopCount
	for i := 0; i < threadCount; i++ {
		go addFlinkrecon(req.Flinkrecon, loopCount)
	}

}

func addFlinkrecon(flinkrecon mongodb.Flinkrecon, loopCount int) {
	for i := 0; i < loopCount; i++ {
		_, err := mongodb.InsertFlinkrecon(flinkrecon)
		if err != nil {
			fmt.Println(err)
		}
	}
}


