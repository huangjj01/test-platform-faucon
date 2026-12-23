package models

import (
	"fmt"
	"log"
	"time"

	"github.com/jinzhu/gorm"
	_ "github.com/jinzhu/gorm/dialects/mysql"
	"github.com/pre/pre-benchmark-service-go/pkg/setting"
	"github.com/pre/pre-benchmark-service-go/pkg/vault"
)

var db *gorm.DB

type Model struct {
	ID         int       `gorm:"primary_key" json:"id"`
	CreateTime time.Time `gorm:"type:datetime;default:CURRENT_TIMESTAMP"` // 创建时间
}

type UUIDRecord struct {
	ID        int       `gorm:"primary_key" json:"id"`
	UUID      string    `gorm:"type:varchar(64);unique_index"`
	CreatedAt time.Time `gorm:"type:datetime;default:CURRENT_TIMESTAMP"`
}

func SaveUUID(uuid string) error {
	record := UUIDRecord{
		UUID:      uuid,
		CreatedAt: time.Now(),
	}
	return db.Create(&record).Error
}

func init() {
	var (
		err      error
		dbType   string
		dbName   string
		user     string
		password string
		host     string
	)

	sec, err := setting.Cfg.GetSection("database")
	if err != nil {
		log.Fatalf("Fail to get section 'database': %v", err)
	}

	dbType = sec.Key("TYPE").String()
	dbName = sec.Key("NAME").String()
	host = sec.Key("HOST").String()
	// tablePrefix = sec.Key("TABLE_PREFIX").String()

	// 数据库账号密码从 Vault 获取，不再从配置文件读取明文。
	creds, err := vault.GetSecret("pre-benchmark-service-go/database")
	if err != nil {
		log.Fatalf("Fail to load database credentials from vault: %v", err)
	}
	user, _ = creds["username"].(string)
	password, _ = creds["password"].(string)

	dsn := fmt.Sprintf("%s:%s@tcp(%s)/%s?charset=utf8&parseTime=True&loc=Local",
		user,
		password,
		host,
		dbName)
	// log.Println(dsn)
	db, err = gorm.Open(dbType, dsn)

	if err != nil {
		log.Println(err)
	}

	gorm.DefaultTableNameHandler = func(db *gorm.DB, defaultTableName string) string {
		return defaultTableName
	}

	db.SingularTable(true)
	db.LogMode(true)
	db.DB().SetMaxIdleConns(10)
	db.DB().SetMaxOpenConns(100)
	// 测试连通性
	err = db.DB().Ping()
	if err != nil {
		log.Fatalf("Error on opening database connection: %s", err.Error())
	}

	fmt.Println("Successfully connected to the database")
	// defer db.Close()
}

func CloseDB() {
	defer db.Close()
}

// 添加一个函数来获取数据库连接
func DB() *gorm.DB {
	return db
}
