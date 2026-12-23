// db/mongo.go
package mongodb

import (
	"context"
	"encoding/json"
	"fmt"
	"log"
	"time"

	"github.com/pre/pre-benchmark-service-go/pkg/vault"
	"go.mongodb.org/mongo-driver/bson"
	"go.mongodb.org/mongo-driver/mongo"
	"go.mongodb.org/mongo-driver/mongo/options"
	// "golang.org/x/exp/rand"
)

var (
	Client *mongo.Client
)

func init() {
	// 初始化 MongoDB 连接
	ctx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
	defer cancel()

	// MongoDB 账号密码从 Vault 获取，避免硬编码明文。
	creds, err := vault.GetSecret("pre-benchmark-service-go/mongodb")
	if err != nil {
		log.Fatalf("Failed to load MongoDB credentials from vault: %v", err)
	}
	user, _ := creds["username"].(string)
	password, _ := creds["password"].(string)

	uri := fmt.Sprintf("mongodb://%s:%s@mock-mongodb.example.com:27017/mock_trade_db?retryWrites=false", user, password)
	clientOptions := options.Client().ApplyURI(uri)
	Client, err = mongo.Connect(ctx, clientOptions)
	if err != nil {
		log.Fatalf("Failed to connect to MongoDB: %v", err)
	}
	// 测试连接
	err = Client.Ping(ctx, nil)
	if err != nil {
		log.Fatalf("Failed to ping MongoDB: %v", err)
	}
}

func GetCollection(dbName, collectionName string) *mongo.Collection {
	if Client == nil {
		log.Fatal("MongoDB client is not initialized")
	}
	return Client.Database(dbName).Collection(collectionName)
}

func CreateIndexesOnCollections(collection *mongo.Collection, indexes []mongo.IndexModel) {
	ctx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
	defer cancel()
	// 创建索引
	_, err := collection.Indexes().CreateMany(ctx, indexes)
	if err != nil {
		log.Fatalf("Failed to create indexes: %v", err)
	}
}

// InsertDocument 插入文档的函数
func InsertDocument(collection *mongo.Collection, document json.RawMessage) {
	// 获取数据库和集合
	// collection := Client.Database(dbName).Collection(collectionName)
	// 将 JSON 数据转换为 bson.M
	var bsonDoc bson.M
	if err := bson.UnmarshalExtJSON(document, true, &bsonDoc); err != nil {
		log.Fatal("bson exchange error")
	}
	// 自动添加 createTime 字段
	// bsonDoc["createTime"] = randomCreateTime()
	// 插入文档
	_, err := collection.InsertOne(context.TODO(), bsonDoc)
	if err != nil {
		log.Fatal("insert failed")
	}

	// log.Printf("Document inserted successfully with ID: %v\n", insertResult.InsertedID)
}

// // 生成随机时间（三年前到今天之间）
// func randomCreateTime() time.Time {
// 	// 获取当前时间
// 	now := time.Now()

// 	// 计算三年前的时间
// 	threeYearsAgo := now.AddDate(-3, 0, 0)

// 	// 计算时间范围（秒数）
// 	duration := now.Sub(threeYearsAgo).Seconds()

// 	// 生成随机秒数
// 	randomSeconds := rand.Int63n(int64(duration))

// 	// 生成随机时间
// 	return threeYearsAgo.Add(time.Duration(randomSeconds) * time.Second)
// }
