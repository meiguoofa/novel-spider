# novel-spider 公网联调与运行

## 1) 后端启动（8000）

```bash
cd /root/project/novel-spider/backend
source venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

健康检查：

```bash
curl http://<服务器IP>:8000/health
```

## 2) 前端启动（5173）

```bash
cd /root/project/novel-spider/frontend
npm install
cp .env.example .env
# 按需改成你的公网IP
# VITE_API_BASE_URL=http://<服务器IP>:8000/api
npm run dev:public
```

浏览器访问：

```text
http://<服务器IP>:5173
```

## 3) 防火墙与安全组

放行入站端口：
- `5173/tcp`（前端）
- `8000/tcp`（后端 API）

## 4) 功能验证（联调）

1. 打开 `Crawl Tasks` 页面。
2. 输入目标 URL（示例：`https://mingxx.cc/go/?p=1403`）。
3. 点击 `Resolve Target`。
4. 若为 `select` 模式，从候选小说中选择目标。
5. 点击 `Start Crawl` 启动任务。
6. 任务完成后点击 `Check`，再点击 `Download` 下载 ZIP。

## 5) 数据落盘目录

- 图片/音频：`media/images`, `media/audio`
- 章节导出：`media/exports/<novel_slug>/task-<task_id>/`
  - 分章文本：`chapters/*.txt`
  - 下载包：`<novel_slug>.zip`
