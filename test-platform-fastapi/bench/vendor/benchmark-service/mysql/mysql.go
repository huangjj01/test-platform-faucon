// db/mysql.go
package mysql

import (
	"database/sql"
	"encoding/json"
	"fmt"
	"log"
	"math/rand"
	"strings"
	"time"

	// "github.com/google/uuid"

	_ "github.com/go-sql-driver/mysql"
	"github.com/pre/pre-benchmark-service-go/pkg/vault"
)

var (
	DB *sql.DB
)

func init() {
	// 初始化 MySQL 连接，账号密码从 Vault 获取，避免硬编码明文。
	creds, err := vault.GetSecret("pre-benchmark-service-go/mysql")
	if err != nil {
		log.Fatalf("Failed to load MySQL credentials from vault: %v", err)
	}
	user, _ := creds["username"].(string)
	password, _ := creds["password"].(string)

	dsn := fmt.Sprintf("%s:%s@tcp(mock-mysql.example.com:3306)/mock_trade_db", user, password)
	DB, err = sql.Open("mysql", dsn)
	if err != nil {
		log.Fatalf("Failed to connect to MySQL: %v", err)
	}
	// 测试连接
	err = DB.Ping()
	if err != nil {
		log.Fatalf("Failed to ping MySQL: %v", err)
	}
}

func InsertData(tableName string, data json.RawMessage) {
	// 获取数据库连接
	db := DB

	// 生成随机时间（三年前到今天之间）
	createdAt := randomCreateTime()

	// 添加 created_at 字段到数据中
	// 这里需要将 json.RawMessage 转换为 map[string]interface{} 以便添加 created_at 字段
	var dataMap map[string]interface{}
	err := json.Unmarshal(data, &dataMap)
	if err != nil {
		log.Fatalf("Failed to unmarshal data: %v", err)
	}
	dataMap["created_at"] = createdAt
	// dataMap["id"] = uuid.New().String()

	// 构建 SQL 插入语句
	columns := make([]string, 0, len(dataMap))
	placeholders := make([]string, 0, len(dataMap))
	values := make([]interface{}, 0, len(dataMap))
	for column, value := range dataMap {
		columns = append(columns, column)
		placeholders = append(placeholders, "?")
		values = append(values, value)
	}

	query := fmt.Sprintf("INSERT INTO %s (%s) VALUES (%s)", tableName, strings.Join(columns, ", "), strings.Join(placeholders, ", "))
	// log.Printf("values: %v", values)
	// log.Printf("columns: %v", columns)
	// log.Printf("query: %v", query)

	// 执行插入操作
	_, _ = db.Exec(query, values...)
	// if err != nil {
	// 	log.Printf("failed insert: %v", err)
	// }

	// log.Printf("Document inserted successfully into table %s\n", tableName)
}

func randomCreateTime() time.Time {
	// 获取当前时间
	now := time.Now()

	// 计算三年前的时间
	threeYearsAgo := now.AddDate(-3, 0, 0)

	// 计算时间范围（秒数）
	duration := now.Sub(threeYearsAgo).Seconds()

	// 生成随机秒数
	randomSeconds := rand.Int63n(int64(duration))

	// 生成随机时间
	return threeYearsAgo.Add(time.Duration(randomSeconds) * time.Second)
}
