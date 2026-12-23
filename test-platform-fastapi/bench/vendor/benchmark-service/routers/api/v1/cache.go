package v1

import (
    "net/http"
    "sync"
    "github.com/gin-gonic/gin"
)

type TokenInfo struct {
    Did          string `json:"deviceId"`
    UserId       int64  `json:"userId"`
    Token        string `json:"token"`
    RefreshToken string `json:"refreshToken"`
    Slot         int32  `json:"slot"`
    ExpireTime   string `json:"expireTime"`
    Previous     string `json:"previous"`
}

var (
    userIdSuffix int64 = 0
    userIdMutex  sync.Mutex
)

func GetCacheHandler(c *gin.Context) {
    token := c.GetHeader("token")

    prefix := int64(123456780000) // 12位，后三位为0

    userIdMutex.Lock()
    userIdSuffix++
    if userIdSuffix > 1000 {
        userIdSuffix = 1
    }
    suffix := userIdSuffix
    userIdMutex.Unlock()

    userId := prefix + suffix

    info := TokenInfo{
        Did:        generateDid(),
        UserId:     userId,
        Token:      token,
        Slot:       1,
        ExpireTime: "2025-07-12T10:00:00.417+0000",
    }
    c.JSON(http.StatusOK, info)
}