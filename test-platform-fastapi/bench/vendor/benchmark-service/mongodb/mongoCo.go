// db/user.go
package mongodb

import (
	"context"
	"log"
	"time"

	"go.mongodb.org/mongo-driver/mongo"
)

type Flinkrecon struct {
	ID        string    `json:"id,omitempty" bson:"_id,omitempty"`
	Name      string    `json:"name,omitempty" bson:"name,omitempty"`
	Email     string    `json:"email,omitempty" bson:"email,omitempty"`
	Password  string    `json:"password,omitempty" bson:"password,omitempty"`
	CreatedAt time.Time `json:"createdAt,omitempty" bson:"createdAt,omitempty"`
}

var (
	FllinkCollection *mongo.Collection
)

// var (
// 	CmeorderCollection *mongo.Collection
// )

func init() {
	FllinkCollection = GetCollection("mock_trade_db", "flinkrecon")
	// CmeorderCollection = GetCollection("mock_trade_db", "cmeorder") // 注意变量名是CmeorderCollection
	if FllinkCollection == nil {
		log.Fatal("Failed to initialize collections")
	}
}

func InsertFlinkrecon(flinkrecon Flinkrecon) (interface{}, error) {
	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()

	// 设置 createdAt 字段的值为当前时间
	flinkrecon.CreatedAt = time.Now()

	result, err := FllinkCollection.InsertOne(ctx, flinkrecon)
	if err != nil {
		return nil, err
	}
	return result.InsertedID, nil
}
