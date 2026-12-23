package v1

import (
	"encoding/json"
	"fmt"
	"log"
	"net/http"

	"github.com/gin-gonic/gin"
	"github.com/pre/pre-benchmark-service-go/mysql" // 替换为你的项目路径
)

	type InsertMysqlData struct {
		TableName string                 `json:"tableName"`
		ThreadCount int                `json:"threadCount"`
		LoopCount int                `json:"loopCount"`
		Data      json.RawMessage    `json:"data"`
	}

	func InsertMysqlDatas(c *gin.Context){
		var req InsertMysqlData
		if err := c.ShouldBindJSON(&req); err!= nil {
			c.JSON(http.StatusBadRequest, gin.H{"error": err.Error()})
			return
		}
		log.Printf("TableName: %v", req.TableName)
		// log.Printf("Data: %v", req.Data)
		if req.ThreadCount == 1024 {
			for i := 1; i <= req.ThreadCount; i++ {
				table := fmt.Sprintf("%s_%d", req.TableName, i)
				go InsertDatas(table, req.LoopCount, req.Data)
				
			}
		}else{
			for i := 1; i <= req.ThreadCount; i++ {
				go InsertDatas(req.TableName, req.LoopCount, req.Data)
				
			}
		}

		
	}

	func InsertDatas(table string, loopCount int, data json.RawMessage) {
		for i:= 0; i < loopCount; i++ {
			mysql.InsertData(table, data)
		}
	}