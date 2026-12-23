# 性能测试前端改用 wrk2 文案

状态：done

## 设计

- 将性能测试页面的 HTTP 类型展示为 `wrk2`
- 保留内部 `bench_type=http`、接口参数和数据库值，避免破坏现有后端兼容性
- 将方法字段显示为“请求方法”，目标地址显示为“目标 URL”

## 测试用例

- 性能测试 Tab 显示 `wrk2`
- 扩容类型显示 `wrk2`
- 后端请求仍发送 `selectedOption=http`
- 前端 lint 和构建通过

## 开发记录

- 性能测试 Tab 展示改为 `wrk2`
- 目标地址展示改为“目标 URL”，方法字段改为“请求方法”
- 扩容类型展示改为 `wrk2`，内部值继续使用 `http`

## 本地回归

- 前端 `npm run lint` 通过
- 前端 `npm run build:prod -- --mode k8s` 通过

## 测试环境验证

## 结果与遗留问题

- 后端仍保留 `bench_type=http` 作为兼容值
