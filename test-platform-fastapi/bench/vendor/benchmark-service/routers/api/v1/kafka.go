package v1

import (
	"fmt"
	"net/http"
	"time"

	"strings"

	"github.com/gin-gonic/gin"
	"github.com/google/uuid"
	"github.com/pre/pre-benchmark-service-go/middleware"
	"github.com/pre/pre-benchmark-service-go/model/request"
	"github.com/pre/pre-benchmark-service-go/pkg/e"
	"github.com/pre/pre-benchmark-service-go/models"
)

var stop request.StopChan

func SendStop(c *gin.Context) {
	StopGoroutine()
	code := e.SUCCESS
	c.JSON(http.StatusOK, gin.H{
		"code": code,
		"msg":  e.GetMsg(code),
		"data": make(map[string]string),
	})
}

func SendMsgTo(c *gin.Context) {
	var postData request.PostData
    if err := c.ShouldBindJSON(&postData); err != nil {
        c.JSON(http.StatusBadRequest, gin.H{"error": err.Error()})
        return
    }
    if postData.Numberofcycles == 0 {
        stop = make(request.StopChan)
    }
	if postData.Order == "place" {
		for i := 0; i < postData.NumberOfThreadsps; i++ {
        go StartProduceOrder(postData, stop)
    }
	}else if postData.Order == "cancel"  {
		for i := 0; i < postData.NumberOfThreadsps; i++ {
        go StartProduceFromDB(postData, stop)
    }
	}else{
		for i := 0; i < postData.NumberOfThreadsps; i++ {
        go StartProduceTo(postData, stop)
    }
	}
	code := e.SUCCESS
	c.JSON(http.StatusOK, gin.H{
		"code": code,
		"msg":  e.GetMsg(code),
		"data": make(map[string]string),
	})
}

// StartProduceTo 启动一个生产者，将消息发送到Kafka主题
// 参数:
//   - postData: 包含消息内容、主题、键和头信息的结构体
//   - stop: 用于接收停止信号的通道
func StartProduceTo(postData request.PostData, stop request.StopChan) {
	// 如果延迟时间为0
	if postData.Delay == 0 {
		// 如果循环次数为0
		if postData.Numberofcycles == 0 {
			// 无限循环
			for {
				select {
				// 如果接收到停止信号
				case <-stop:
					fmt.Println("Goroutine received stop signal and is shutting down.")
					return
				// 否则
				default:
					// 生成一个新的UUID
					placeholder := "{{UUID}}"
					msg1 := strings.Replace(postData.Msg, placeholder, uuid.New().String(), -1)
					// 发送消息到Kafka主题
					middleware.ProduceMsgH(msg1, postData.Topic, postData.Key, postData.Headers)
				}
			}
		} else {
			// 循环指定次数
			for i := 0; i < postData.Numberofcycles; i++ {
				// 生成一个新的UUID
				placeholder := "{{UUID}}"
				// u := uuid.New().String()
				msg1 := strings.Replace(postData.Msg, placeholder, uuid.New().String(), -1)
				//  _ = models.SaveUUID(u)
				// 发送消息到Kafka主题
				middleware.ProduceMsgH(msg1, postData.Topic, postData.Key, postData.Headers)
			}
		}
	} else {
		// 无限循环
		for {
			select {
			// 如果接收到停止信号
			case <-stop:
				fmt.Println("Goroutine received stop signal and is shutting down.")
				return
			// 否则
			default:
				// 生成一个新的UUID
				placeholder := "{{UUID}}"
				msg1 := strings.Replace(postData.Msg, placeholder, uuid.New().String(), -1)
				// 发送消息到Kafka主题
				middleware.ProduceMsgH(msg1, postData.Topic, postData.Key, postData.Headers)
				// 延迟指定时间
				duration := time.Duration(postData.Delay) * time.Millisecond
				time.Sleep(duration)
			}
		}
	}
}

func StartProduceOrder(postData request.PostData, stop request.StopChan) {
	// 如果延迟时间为0
	if postData.Delay == 0 {
		// 如果循环次数为0
		if postData.Numberofcycles == 0 {
			// 无限循环
			for {
				select {
				// 如果接收到停止信号
				case <-stop:
					fmt.Println("Goroutine received stop signal and is shutting down.")
					return
				// 否则
				default:
					// 生成一个新的UUID
					placeholder := "{{UUID}}"
					msg1 := strings.Replace(postData.Msg, placeholder, uuid.New().String(), -1)
					// 发送消息到Kafka主题
					middleware.ProduceMsgH(msg1, postData.Topic, postData.Key, postData.Headers)
				}
			}
		} else {
			// 循环指定次数
			for i := 0; i < postData.Numberofcycles; i++ {
				// 生成一个新的UUID
				placeholder := "{{UUID}}"
				u := uuid.New().String()
				msg1 := strings.Replace(postData.Msg, placeholder, u, -1)
				 _ = models.SaveUUID(u)
				// 发送消息到Kafka主题
				middleware.ProduceMsgH(msg1, postData.Topic, postData.Key, postData.Headers)
			}
		}
	} else {
		// 无限循环
		for {
			select {
			// 如果接收到停止信号
			case <-stop:
				fmt.Println("Goroutine received stop signal and is shutting down.")
				return
			// 否则
			default:
				// 生成一个新的UUID
				placeholder := "{{UUID}}"
				msg1 := strings.Replace(postData.Msg, placeholder, uuid.New().String(), -1)
				// 发送消息到Kafka主题
				middleware.ProduceMsgH(msg1, postData.Topic, postData.Key, postData.Headers)
				// 延迟指定时间
				duration := time.Duration(postData.Delay) * time.Millisecond
				time.Sleep(duration)
			}
		}
	}
}

func StartProduceFromDB(postData request.PostData, stop request.StopChan) {
    // 查询 uuid_records 表获取所有 UUID
    var uuidRecords []models.UUIDRecord
    if err := models.DB().Find(&uuidRecords).Error; err != nil {
        fmt.Printf("Error querying UUID records: %v\n", err)
        return
    }

    // 如果没有找到记录，直接返回
    if len(uuidRecords) == 0 {
        fmt.Println("No UUID records found in the database")
        return
    }

    // 计算需要循环的次数（向上取整）
    cycles := postData.Numberofcycles
    if cycles == 0 {
        cycles = 1 // 默认至少发送一次
    }
    
    totalRecords := len(uuidRecords)
    totalMessages := cycles * totalRecords

    // 如果延迟时间为0
    if postData.Delay == 0 {
        for i := 0; i < totalMessages; i++ {
            select {
            // 如果接收到停止信号
            case <-stop:
                fmt.Println("Goroutine received stop signal and is shutting down.")
                return
            // 否则
            default:
                // 循环使用数据库中的UUID
                record := uuidRecords[i%totalRecords]
                // 使用数据库中的 UUID
                placeholder := "{{UUID}}"
				msg1 := strings.Replace(postData.Msg, placeholder, uuid.New().String(), -1)

				cancelTargetOrderId := "{{target}}"
                msg2 := strings.Replace(msg1, cancelTargetOrderId, record.UUID, -1)
				fmt.Println("msg2:", msg2)
                // 发送消息到Kafka主题
                middleware.ProduceMsgH(msg2, postData.Topic, postData.Key, postData.Headers)
            }
        }
    } else {
        // 带延迟的发送
        for i := 0; i < totalMessages; i++ {
            select {
            // 如果接收到停止信号
            case <-stop:
                fmt.Println("Goroutine received stop signal and is shutting down.")
                return
            // 否则
            default:
                // 循环使用数据库中的UUID
                record := uuidRecords[i%totalRecords]
                // 使用数据库中的 UUID
                placeholder := "{{UUID}}"
                msg1 := strings.Replace(postData.Msg, placeholder, record.UUID, -1)
				cancelTargetOrderId := "{{target}}"
                msg2 := strings.Replace(msg1, cancelTargetOrderId, record.UUID, -1)
				fmt.Println("msg2:", msg2)
                // 发送消息到Kafka主题
                middleware.ProduceMsgH(msg2, postData.Topic, postData.Key, postData.Headers)
                // 延迟指定时间
                duration := time.Duration(postData.Delay) * time.Millisecond
                time.Sleep(duration)
            }
        }
    }
}


func StopGoroutine() {
	close(stop) // 关闭channel将发送停止信号给goroutine
}

