// Package vault 提供从 HashiCorp Vault 读取密钥的统一封装，
// 用于替换项目中原先散落的明文密码/密钥。
//
// 使用方式：
//   - 通过环境变量 VAULT_ADDR 指定 Vault 地址（默认 http://127.0.0.1:8200）
//   - 通过环境变量 VAULT_TOKEN 指定访问 Vault 的 token
//   - 通过环境变量 VAULT_KV_MOUNT 指定 KV v2 的挂载点（默认 secret）
//
// 密钥统一存放在 KV v2 引擎中，读取时给出相对路径与字段名即可。
package vault

import (
	"context"
	"fmt"
	"os"
	"sync"
	"time"

	vaultapi "github.com/hashicorp/vault/api"
)

var (
	client     *vaultapi.Client
	clientErr  error
	clientOnce sync.Once
)

// kvMount 返回 KV v2 引擎的挂载点，默认为 "secret"。
func kvMount() string {
	if m := os.Getenv("VAULT_KV_MOUNT"); m != "" {
		return m
	}
	return "secret"
}

// Client 返回一个单例的 Vault 客户端。
// 地址取自 VAULT_ADDR，token 取自 VAULT_TOKEN（若为空则依赖 Vault 默认的
// token 解析逻辑，例如 ~/.vault-token）。
func Client() (*vaultapi.Client, error) {
	clientOnce.Do(func() {
		config := vaultapi.DefaultConfig() // 读取 VAULT_ADDR 等标准环境变量
		if err := config.Error; err != nil {
			clientErr = fmt.Errorf("vault 配置初始化失败: %w", err)
			return
		}

		c, err := vaultapi.NewClient(config)
		if err != nil {
			clientErr = fmt.Errorf("创建 vault 客户端失败: %w", err)
			return
		}

		// 允许通过环境变量显式设置 token，覆盖默认解析结果。
		if token := os.Getenv("VAULT_TOKEN"); token != "" {
			c.SetToken(token)
		}

		client = c
	})
	return client, clientErr
}

// GetSecret 从 KV v2 引擎读取指定路径下的所有字段。
// path 为相对挂载点的密钥路径，例如 "pre-benchmark-service-go/database"。
func GetSecret(path string) (map[string]interface{}, error) {
	c, err := Client()
	if err != nil {
		return nil, err
	}

	ctx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
	defer cancel()

	secret, err := c.KVv2(kvMount()).Get(ctx, path)
	if err != nil {
		return nil, fmt.Errorf("读取 vault 密钥 %q 失败: %w", path, err)
	}
	if secret == nil || secret.Data == nil {
		return nil, fmt.Errorf("vault 密钥 %q 不存在或为空", path)
	}
	return secret.Data, nil
}

// GetString 读取指定路径下某个字段的字符串值。
func GetString(path, key string) (string, error) {
	data, err := GetSecret(path)
	if err != nil {
		return "", err
	}
	v, ok := data[key]
	if !ok {
		return "", fmt.Errorf("vault 密钥 %q 中不存在字段 %q", path, key)
	}
	s, ok := v.(string)
	if !ok {
		return "", fmt.Errorf("vault 密钥 %q 中字段 %q 不是字符串类型", path, key)
	}
	return s, nil
}
