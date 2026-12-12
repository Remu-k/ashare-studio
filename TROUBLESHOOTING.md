# 常见问题与售后排查手册（Troubleshooting）

遇到问题时，先在终端运行一条命令生成**自动脱敏诊断包**（不含任何 Token、密码或完整用户目录）：

```bash
ashare-studio export-diag --output studio_diagnostics.json
```

或在 Web 页面「① 向导与数据」点击**「导出脱敏诊断 JSON」**，将该文件发给助教即可快速定位。

---

## 高频问题 Top 10

1. **Windows 报错 `ImportError: DLL load failed while importing _ssl`**
   - **原因**：虚拟环境 `.venv` 创建在包含中文字符的目录路径中。
   - **解决**：将虚拟环境建在纯英文路径（例如 `python -m venv C:\venvs\ashare-studio`），或直接改用 `docker compose up`。
2. **启动提示端口 `8080` 被占用 (`Address already in use`)**
   - **解决**：换一个端口启动：`ashare-studio serve --port 8090 --open`（或在 `.env` 设置 `ASHARE_STUDIO_PORT=8090`）。
3. **打开网页后提示 `403 缺少或无效的本地会话令牌`**
   - **原因**：服务重启后旧标签页仍缓存着旧令牌，或使用了非 `127.0.0.1`/`localhost` 的代理域名。
   - **解决**：直接刷新浏览器（`Ctrl+F5`），并确保通过 `http://127.0.0.1:8080` 访问。
4. **免费 AKShare 拉取行情超时或偶发限流**
   - **解决**：先将股票池缩减至 10–20 只并缩短日期区间；离线学习阶段优先使用「方案 A · 10 秒离线教学向导」。
5. **Tushare 提示权限或积分不足**
   - **解决**：检查您本人的 Tushare 账号积分等级；也可在页面①改选免 Token 的 AKShare 或离线模式。
6. **界面图表空白或未撑满宽度**
   - **解决**：离线 ECharts 位于 `frontend/vendor/echarts.min.js`，请检查浏览器控制台无 404，并避免开启屏蔽本地脚本的插件。
7. **想改用 SQL Server 或 PostgreSQL 替代内置 SQLite**
   - **解决**：安装 `pip install ".[mssql]"`，在 `.env` 配置 `ASHARE_STUDIO_DB_BACKEND=mssql` 或直接设置 `ASHARE_STUDIO_DB_URL`。
8. **Docker 启动后数据重启丢失**
   - **解决**：使用 `docker compose up`（已声明持久卷 `studio_data:/app/data`），勿删除命名卷。
9. **运行报错 `因子尚未计算` 或 `数据库暂无行情数据`**
   - **解决**：按左侧导航顺序从「① 向导与数据」点击一键初始化，等待进度条到 100% 即可。
10. **导出 CSV 用 Excel 打开中文乱码**
    - **解决**：`ashare-studio` 导出的 CSV 已自动带 UTF-8 BOM (`\ufeff`)，Windows Excel 直接双击即可正常显示中文。
