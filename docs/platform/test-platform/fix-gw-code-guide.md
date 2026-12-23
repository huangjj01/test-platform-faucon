# fix-gw 源码导读：从一条 JSON 用例到 FIX 回报

状态：reference  
用途：说明一次性 FIX 客户端从 JSON 用例到回报判定的代码路径  
适用范围：`fix-gw/`  
核对时间：2026-12-21  
唯一事实来源：`fix-gw/src/` 和 `fix-gw/tests/`

项目名 fix-gw 指整个一次性测试客户端。要看自动化怎么跑，先读 `engine/`。要看 QuickFIX 怎么连、怎么收发，直接读 `gateway/`。两部分在同一个 Python 进程中，通过函数调用和内存队列协作。

**建议先打开 [step_runner.py](../../../fix-gw/src/engine/step_runner.py) 的 execute()，对照 [六步用例](../../../fix-gw/cases/case-demo.json) 阅读。** 函数上半段处理 assert，下半段处理 place、replace、cancel。实际执行第一步下单时先走下半段，第二步断言才走上半段。

## 一、代码归属

| 归属 | 从哪里看 | 读这段代码能回答什么 |
|---|---|---|
| 程序入口 | [main.py](../../../fix-gw/src/main.py) 的 main | 谁启动连接、等登录、加载文件、循环整批、统计退出码？ |
| 自动化编排 | [engine/case_parser.py](../../../fix-gw/src/engine/case_parser.py) 的 load、validate | 步骤乱序怎么办？为什么不允许连续下两单？ |
| 自动化编排 | [engine/case_runner.py](../../../fix-gw/src/engine/case_runner.py) 的 run_case | 谁遍历一条用例？失败后为什么还能跑下一条？ |
| 自动化编排 | [engine/step_runner.py](../../../fix-gw/src/engine/step_runner.py) 的 execute | 当前步骤该发单还是等回报？什么时候更新订单？ |
| 用例状态 | [engine/context.py](../../../fix-gw/src/engine/context.py) 的 Context | 改单没填价格时沿用哪个值？首个 OrderID 存在哪里？ |
| 订单字段映射 | [actions/orders.py](../../../fix-gw/src/actions/orders.py) 的 build | 谁把 place 变成 D、qty 变成 38？谁生成 11 和 41？ |
| 自动化断言 | [actions/assertion.py](../../../fix-gw/src/actions/assertion.py) 的 check | 谁解析占位符？为什么价格 10 和 10.00 相等？ |
| FIX 通信 | [gateway/initiator.py](../../../fix-gw/src/gateway/initiator.py) 的 connect、send、fields | 谁创建 QuickFIX 引擎、封装消息、调用 sendToTarget、拆解回报？ |
| FIX 通信 | [gateway/application.py](../../../fix-gw/src/gateway/application.py) 的 Gateway | 谁收到登录及业务回调？谁从队列中找对应请求的回报？ |
| 测试输出 | [report/events.py](../../../fix-gw/src/report/events.py) 的 log | 谁把各层传来的事件逐行写到标准输出？ |

`actions/` 横跨两种职责。orders.build 懂订单协议，返回普通字段字典。assertion.check 懂预期值，接收两个字典和上下文变量。两者都不控制步骤顺序。当前编排层直接调用 send 和 Gateway.receive，单独替换通信实现时需要检查这两个调用点。

## 二、两条执行路径如何接上

~~~text
主线程                                             QuickFIX 回调线程
main → connect 启动引擎
     → ready.wait()  ←──────────────────────────── onLogon → ready.set()
     → load 校验全文件，按例内 sequence 排序
     → 每例 run_case 创建 Context
         → 每步 execute
            place / replace / cancel
              build → send → sendToTarget ──发往──→ 对端 FIX 服务
            assert                                     ↓ 回报
              receive(当前 11) ←── inbox 队列 ←── fromApp → fields
              check → confirm → 下一步
     → 汇总 → 离开 with → engine.stop()
~~~

回调由 QuickFIX 触发。send 返回时，测试程序只知道本地提交结果。对端可能很快回复，早到的消息先由 fromApp 放入 inbox。也可能执行到 assert 时还没收到，receive 就在队列上等待。两种情况走同一段代码。

receive 取出首条 11 匹配的消息，不匹配的记录为 ignored 后丢弃。匹配后由 check 判断 35、150、39 等字段。即使随后还有另一条符合预期的回报，首条匹配消息的字段错误也会让本例失败。当前只支持串行、一次一个待确认请求，不适合并发订单或多阶段回报。

## 三、逐步跟踪示例中的变量

用 A、B、C 代表客户端生成的三个请求号，O 代表服务端分配的订单号。下表只列关键字段。每个请求都经过 build 和 send，每个 assert 都经过 receive、check 和 confirm。

| sequence | 步骤 | 本步发生什么 | 完成后的状态 |
|---|---|---|---|
| 1 | place | 发送 35=D、11=A、38=100、44=10.00 | pending 有量价，order 仍为空 |
| 2 | assert | 校验 150=0、39=0、37 非空 | 保存 $order=O，order 确认为 100 股、10.00 |
| 3 | replace | 复制 order，改成 200 股、10.25，发送 35=G、11=B、41=A | pending 已更新，order 暂时仍为 100 股 |
| 4 | assert | 检查 11=B、41=A、37=O、150=5、39=0 及量价 | 通过后 order 更新为 200 股、10.25 |
| 5 | cancel | 发送 35=F、11=C、41=B、38=200，不带 44 | $request=C，$previous=B |
| 6 | assert | 校验 37=O、150=4、39=4、151=0 | 用例结束。服务端移除活动订单，客户端上下文随本例结束释放 |

特别留意四种编号。JSON 的 sequence 决定执行顺序。FIX 34 是引擎管理的会话报文序号。11 和 41 串起请求链。37 表示同一笔服务端订单。客户端用 11 找消息，再按 expect 检查 37。用例的 $order 保存的是 37，Context.order 则是已确认的请求参数字典。

## 四、调试时从哪里下断点

以第 4 步报价格错误为例，先看第 3 步 sent 的 44，再看第 4 步 received 的 44。

- 发出的价格错了，检查 orders.build 中的 step、order 和生成的 msg。
- 发出正确，收到的价格错了，检查目标服务。使用本地模拟器时按 [Simulator.fromApp](../../../fix-server/src/gateway/application.py) → [Book.process](../../../fix-server/src/order/order_manager.py) → [execution_report](../../../fix-server/src/report/execution_report.py) 跟踪。模拟器独立处理订单，不读取 expect。
- 收发都正确，检查 assertion.check 中的 tag、got、want，以及 JSON 对应的 expect。
- 没有 received，先看 Gateway.fromApp 是否收到消息，再看 receive 的 key 和 ignored 中的 11。断点暂停过久可能影响心跳和等待时限。

断言不符或等待超时由 run_case 捕获，当前用例返回 False，main 继续下一例，汇总后退出码为 1。登录失败、文件非法和向上抛出的连接异常由 main 处理，退出码为 2。全部通过返回 0。

## 五、会话和订单分别存在哪里

| 生命周期 | 保存内容 | 代码位置 |
|---|---|---|
| 每条用例 | order、pending、variables | Context，每次 run_case 新建 |
| 客户端进程 | 登录事件、回报队列 | Gateway，整批复用 |
| 两端各自的 FIX 会话 | 收发序号、可重发的已发送消息 | 各自 connect 中的 MemoryStoreFactory |
| 模拟器每次登录 | 活动订单和用过的请求号 | Simulator.onLogon 新建 Book |

[客户端配置](../../../fix-gw/config/initiator.cfg) 和 [服务端配置](../../../fix-server/config/acceptor.cfg) 都在登录、登出时重置会话。Resend 属于 QuickFIX 会话层，重跑 JSON 步骤会生成新的请求号。当前没有 FileStore，无法靠 inbox、订单快照或测试日志恢复上次进程的会话。
