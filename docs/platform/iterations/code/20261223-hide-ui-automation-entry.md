# 隐藏 UI 自动化前端入口

状态：done

## 设计

- 从 `test-platform-web/src/router/index.js` 移除 `/ui` 菜单路由
- 保留后端 UI 自动化接口和旧页面文件，当前入口不可见且直接访问落到 404
- 不改变接口自动化、DMA、Benchmark、Mock 和 Consul 页面

## 测试用例

- 前端路由中不再出现 `/ui` 菜单入口
- 前端 lint 通过
- 前端构建通过
- 其他主要菜单路由保持存在

## 开发记录

- 已从 `test-platform-web/src/router/index.js` 移除 `/ui` 路由及菜单入口

## 本地回归

- `npm run lint` 通过
- `npm run build:prod -- --mode k8s` 通过
- 构建仅产生 Browserslist 和资源体积警告，没有编译失败

## 测试环境验证

## 结果与遗留问题

- UI 自动化旧页面和后端接口仍保留，直接访问 `/ui` 会进入 404
