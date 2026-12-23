package v1

import (
	"net/http"

	"github.com/gin-gonic/gin"
	"github.com/pre/pre-benchmark-service-go/models"
)

type Test struct {
	Name              string `json:"name"`
	Email             string `json:"email"`
	NumberOfThreadsps int    `json:"numberOfThreadsps"`
	Numberofcycles    int    `json:"numberofcycles"`
}

func InsertData(c *gin.Context) {
	var test Test
	if err := c.ShouldBindJSON(&test); err != nil {
		c.JSON(http.StatusBadRequest, gin.H{"error": err.Error()})
		return
	}
	name := test.Name
	email := test.Email
	numberOfThreadsps := test.NumberOfThreadsps
	numberofcycles := test.Numberofcycles
	for i := 0; i < numberOfThreadsps; i++ {
		go Add(name, email, numberofcycles)
	}

}

func Add(name string, email string, numberofcycles int) {
	for i := 0; i < numberofcycles; i++ {
		models.AddTag(name, email)
	}
}
