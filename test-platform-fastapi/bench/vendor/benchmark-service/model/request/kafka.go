package request

type PostData struct {
	Topic             string  `json:"topic"`
	Key               string  `json:"key"`
	Delay         int  `json:"delay"`
	NumberOfThreadsps int     `json:"numberOfThreadsps"`
	Numberofcycles    int     `json:"numberofcycles"`
	Msg               string  `json:"msg"`
	Order               string  `json:"order"`
	Headers map[string]string `json:"headers"`
}



// StopChan 是用于控制goroutine停止的信号channel的别名
type StopChan chan struct{}

// type ProduceConfig struct {
// 	Msg          string
// 	Topic        string
// 	Key          string
// 	Headers      map[string]string
// 	Delay        int
// 	Stop         StopChan
// 	Numberofcycles int
// }