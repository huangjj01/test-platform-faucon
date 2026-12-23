package main

import (
	"fmt"
	"log"
	"net/http"
	"os"
	"os/signal"
	"syscall"

	"github.com/hashicorp/consul/api"
	"github.com/pre/pre-benchmark-service-go/pkg/setting"
	"github.com/pre/pre-benchmark-service-go/routers"
	"github.com/unknwon/com"
)

func main() {
	// 从配置文件取consul信息
	sec, err := setting.Cfg.GetSection("consul")
	if err != nil {
		log.Fatalf("Fail to get section 'consul': %v", err)
	}

	// 获取consul服务的ID
	// serviceId := sec.Key("ID").MustString("")
	// 获取consul服务的名称
	serviceName := sec.Key("NAME").MustString("")
	// 获取consul服务的地址
	address := os.Getenv("spring.cloud.consul.host") + ":8500"
	fmt.Printf("consul address is:%s \n", address)

	// 获取服务的IP地址
	serverIP := os.Getenv("POD_IP")
	fmt.Printf("consul serverIP is:%s \n", serverIP)
	// 获取服务的端口号
	serverPort := os.Getenv("SERVER_PORT")
	fmt.Printf("consul serverPort is:%s \n", serverPort)

	serviceId := sec.Key("ID").MustString("") + "+" + serverIP


	// 创建一个HTTP服务器
	s := &http.Server{
		Addr:           fmt.Sprintf(":%d", setting.HTTPPort),
		Handler:        routers.InitRouter(),
		ReadTimeout:    setting.ReadTimeout,
		WriteTimeout:   setting.WriteTimeout,
		MaxHeaderBytes: 1 << 20,
	}

	// 启动HTTP服务器
	go func() {
		if err := s.ListenAndServe(); err != nil && err != http.ErrServerClosed {
			log.Fatalf("Failed to start HTTP server: %v", err)
		}
	}()

	// 配置 Consul 客户端
	consulConfig := api.DefaultConfig()
	consulConfig.Address = address // 指定 Consul 的地址

	// 创建 Consul 客户端
	consulClient, err := api.NewClient(consulConfig)
	if err != nil {
		log.Fatalf("Failed to create Consul client: %v", err)
	}

	// 注册服务到 Consul
	if err := registerService(consulClient, serviceId, serviceName, serverPort, serverIP); err != nil {
		log.Fatalf("Failed to register service: %v", err)
	}

	// 等待信号以优雅地关闭服务
	quit := make(chan os.Signal, 1)
	signal.Notify(quit, syscall.SIGINT, syscall.SIGTERM)
	<-quit

	// 注销服务
	if err := deregisterService(consulClient, serviceId); err != nil {
		log.Fatalf("Failed to deregister service: %v", err)
	}

	log.Println("Service gracefully stopped")
}

// registerService 将服务注册到 Consul
// 参数:
//   - consulClient: Consul 客户端
//   - serviceID: 服务的唯一标识符
//   - serviceName: 服务的名称
//   - servicePort: 服务的端口号
//   - serverIP: 服务的IP地址
// 返回值:
//   - error: 注册过程中发生的错误
func registerService(consulClient *api.Client, serviceID, serviceName string, servicePort string, serverIP string) error {
	// 创建一个 AgentServiceRegistration 结构体，用于描述服务的注册信息
	registration := &api.AgentServiceRegistration{
		// 设置服务的唯一标识符
		ID:      serviceID,
		// 设置服务的名称
		Name:    serviceName,
		// 将服务端口号从字符串转换为整数
		Port:    com.StrTo(servicePort).MustInt(),
		// 设置服务的IP地址
		Address: serverIP, // 服务的地址
		// Check: &api.AgentServiceCheck{
		//     HTTP:     "http://localhost:8080/",
		//     Interval: "10s",
		//     Timeout:  "5s",
		// },
	}

	// 使用 Consul 客户端注册服务
	return consulClient.Agent().ServiceRegister(registration)
}

// 从 Consul 注销服务
func deregisterService(consulClient *api.Client, serviceID string) error {
	return consulClient.Agent().ServiceDeregister(serviceID)
}
