# Co-Watch

**简体中文** · [English](README.en.md) · [Türkçe](README.tr.md) · [![tests](https://github.com/erkinavcii/CoWatch/actions/workflows/tests.yml/badge.svg)](https://github.com/erkinavcii/CoWatch/actions/workflows/tests.yml)

和远方的朋友同一时间看同一部电影，每个人选自己的字幕语言。你可以看中文 + 英文字幕，朋友那边看俄文 + 英文。

![两位观看者同一时刻看同一部电影：左边是中文和英文字幕，旁边是聊天；右边是俄文字幕。两边都能看到对方的指针和画笔圈出的圆圈。](docs/images/two-viewers.png)

- **自己的字幕：**每位观看者选一种主字幕语言和一种第二字幕语言；所有人的电影保持同步。
- **原画质，自己的电脑：**主持人的文件或种子只要浏览器能播，就原样推流（走 Funnel 时，过重的文件会转换到适合其带宽的大小）；不用上传、不用注册账号、不用租服务器。
- **一个链接发给朋友：**用 Tailscale Funnel（Tailscale 的公网分享功能），朋友只需要一个浏览器。
- **一起看：**语音、摄像头、共享屏幕、聊天，还有画面上的指针和画笔，落在每块屏幕上电影的同一个位置。
- **Stremio 插件：**目录、片源和字幕来自你自己选的插件（Stremio 是流媒体播放器，它的插件生态提供片目目录和来源）；内置的只有不托管任何内容的插件。

第一阶段（MVP）：你自己的视频文件或一个种子 → 以原画质推流（不重新编码）→ 在每个人的浏览器里同步播放 + 各自的双字幕。

## 工作原理

```
本地文件 ────────────────────────────────────┐
磁力链接 ──> torrent helper (Node, webtorrent) ──┴──> ffmpeg（视频直拷，音频 AAC 立体声）──> HLS
                                                                                               │
           房间 + 同步服务器 (FastAPI, WebSocket) <──── play/pause/seek ──── 浏览器 (hls.js)
```

- 每个人在自己的浏览器里播同一条 HLS 流：不是共享屏幕，没有画质损失。
- 服务器是唯一的事实来源：`playing`、`position`、`updatedAt`。某个客户端漂移超过 1 秒就跳转；漂移在 0.1 到 1 秒之间时，用 5% 的变速追赶。
- 如果某位观看者的浏览器在电影继续播放时不再显示新画面（黑屏），4 秒后只有他自己跳回房间所在的位置；一分钟内再发生一次，就重新加载整条流。暗场不算黑屏：它仍然是每秒 24 帧。每个正在播放的页面每隔几秒还会把自己画面的亮度告诉服务器；当同一电影时刻一个页面是黑的、另一个是亮的（暗场对所有人都是暗的），黑的那个页面用同样的方法自愈。电影还没到达的页面（慢链路上第一段可能要等一分钟）不算黑屏：会放着不管一分半钟，而不是重新开始。播放器错误、黑屏（连同播放器的数字：缓冲、帧数、流）以及每一次等慢观看者的记录（谁、在哪、等了多久），都会写进主持人电脑上的 `data/playback.log`，带上名字和电影时间。
- 如果有人缓冲卡住了，房间就停在他停下的地方，等他至少缓冲好 3.5 秒，所有人一起继续。电影完全还没开始到达的观看者（新电影的第一段，或者跳转之后，链路又慢），3 秒后也算卡住，免得他的屏幕还黑着、房间却已经往前走了。两分钟内再次卡住的人，下一次要多攒一些（10 秒，然后 20 秒），这样慢链路换来的是几次较长的停顿，而不是很多次短停；安稳两分钟后降回去。默认**没人掉队**：所有人等卡住的观看者追上（只有连接彻底断掉的人才退出，让其他人继续）。如果你愿意，设置 → 有人卡住时（或者 `.env` 里的 `BUFFER_WAIT=skip`）可以打开**60 秒规则**：卡住超过 20 秒的观看者不再拖住房间，接下来 60 秒内也不能再暂停房间，准备好之后自己跳回来。
- **谁的链路跟得上：**每个播放器测量自己的电影片段到达得有多快，每 10 秒告诉其他人。把鼠标悬停在顶部的名字上（或者点它）会显示类似“3.1 Mbps · 电影 4.7 Mbps”；链路低于电影码率 1.2 倍时，名字下面有一条红线。同一位观看者五分钟内卡住三次时，主持人（和受信任的朋友）会收到一条通知，说明他的链路有多快、电影需要多少，带“降低画质”（打开设置 → 画质），走 Funnel 时还有“改用 Tailscale Serve”；十分钟内不再为这位观看者重复通知。
- 字幕从不烧进视频：每个浏览器按电影时钟绘制自己选的字幕（`film time = video.currentTime + streamStart`）。偏移（±ms）、字号和高度都是个人的。
- 字幕按文件的 OpenSubtitles 哈希保存（OpenSubtitles 是字幕库网站），所以同一部电影再次打开时字幕已经就绪，不管来自种子还是本地文件。
- 跳到还没准备好的部分会从那一点重启 ffmpeg（音视频处理工具）；种子会先下载那一部分。

## 系统要求

| | 谁 | 说明 |
|---|---|---|
| Python 3.10+ | 主持人 | |
| Node.js 22+ | 主持人 | 只有种子需要 |
| ffmpeg + ffprobe | 主持人 | 必须在 PATH 里 |
| Tailscale | 主持人 + 观看者 | 免费个人版就够了 |
| 一款当前版本的浏览器 | 所有人 | Chrome、Edge、Firefox、Safari |

Windows 快速安装（一行一条命令）：

```powershell
winget install Python.Python.3.12
winget install OpenJS.NodeJS.LTS
winget install Gyan.FFmpeg
winget install Tailscale.Tailscale
```

## 安装

**Windows 安装包：**[`CoWatch-Setup-<version>.exe`](https://github.com/erkinavcii/CoWatch/releases/latest)（在 Releases 页面）只为当前用户安装 Co-Watch（不需要管理员权限），内置 ffmpeg 和 Node，有开始菜单快捷方式和卸载程序。启动后托盘里（时钟旁边）出现一个图标，浏览器里打开房间。图标的菜单可以打开房间、复制朋友链接、打开设置或者退出；退出同时会停掉 HTTPS 链接和 torrent helper。它以“任何有链接的人（Funnel）”模式启动，所以只需要安装 Tailscale，分享卡片会告诉你该做什么。设置和房间密钥放在 `%APPDATA%\CoWatch`，更新或卸载应用时都会保留。Windows SmartScreen 第一次会警告这是一个未签名的应用：“更多信息 → 仍要运行”。有新版本时应用会告诉主持人：它每天向 GitHub 查询一次最新发布，分享卡片和设置里会显示“Co-Watch 0.3.0 已发布”并附上页面链接（什么都不会自己更新；`UPDATE_CHECK=0` 可以关掉这个检查）。设置和托盘菜单会显示你正在运行的版本。

构建安装包：`.\tools\build_windows.ps1`（需要下文的 `.venv`、Inno Setup 6 和 torrent helper 的 npm 包；它会下载一次 ffmpeg 和 Node）。`python tray.py` 从源码运行同一个托盘应用。版本号只写在一处，`server/version.py`；脚本从那里读取。

发布由 GitHub Actions 构建（`.github/workflows/release.yml`）：修改 `server/version.py` 里的 `VERSION`，提交，然后推送一个匹配的标签（`git tag -a v0.3.0 -m "what changed"`，`git push origin v0.3.0`）。工作流在 Windows 上构建安装包并放到该标签的发布里；如果发布还不存在，就用标签的说明文字作为发布说明来创建。

从源码运行（供开发者，以及其他系统），Windows（PowerShell，在项目文件夹里）：

```powershell
py -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
cd torrent-helper; npm.cmd install; cd ..
copy .env.example .env      # optional, for developers: settings normally go on the settings page
.\.venv\Scripts\python run.py
```

Python 包装进项目的 `.venv` 文件夹。用 `npm.cmd` 而不是 `npm`，可以避开 PowerShell 的脚本执行策略。如果没有 `py`，第一行用 `python`。macOS/Linux 上：`pip install -r requirements.txt`，`cd torrent-helper && npm install && cd ..`，`python3 run.py`。

从源码运行时建一个桌面快捷方式：`powershell -ExecutionPolicy Bypass -File tools\masaustu-kisayolu.ps1` 会在桌面上放一个“CoWatch”快捷方式（做一次就够）。它运行 `tools\cowatch-baslat.ps1`，Tailscale 没开时先启动它，服务器没运行时在新窗口里启动 `run.py`，然后在浏览器里打开房间。它读端口的方式和 `run.py` 一样：环境变量、`.env` 或设置。关掉浏览器标签页，服务器继续运行；关掉那个控制台窗口（或 Ctrl+C）就停掉它，连同 torrent helper 和 Tailscale 链接一起停。

`run.py` 会打印两个链接（它的控制台消息是土耳其语）：

```
Bu bilgisayardan:  http://localhost:8000/?k=KEY                  <- this computer
Arkadaşlar için:   https://pc.tail1234.ts.net/?k=KEY              <- send this one to your friend
```

链接里的密钥是房间的密码；浏览器第一次访问时把它存成 cookie。它放在 `data/access_key.txt`；设置 → 高级里的“生成新的房间密钥”可以换掉它，旧链接随之失效。

**安装向导：**应用第一次启动时（安装包或 `run.py`），主持人的页面会打开一个带进度条的简短向导：语言、朋友怎么进来、Tailscale、朋友链接、可选的 OpenSubtitles 账号和可选的插件。它每隔几秒自己检查每一步：打开 Tailscale 的下载页面，等 Tailscale 装好后继续（它在 PATH 和常见文件夹里找；“我装在了别的文件夹”可以手动选 `tailscale.exe`），显示登录时该点哪里（Windows 上画了一个托盘菜单），等登录完成，然后等链接。它只推荐自己不托管电影的插件（Stremio 官方的 OpenSubtitles v3；Cinemeta 和 Public Domain Movies 已经内置）。最后，一个光标会指出链接、设置、浏览、电影和字幕分别在哪里。在任何一步关闭它，向导也就结束了；分享卡片上的“安装向导”按钮可以重新打开。

**分享卡片和设置：**在主持人的电脑上，页面会显示一张“分享”卡片：带复制按钮和二维码的朋友链接，以及 Tailscale 的状态和该做什么（下载它、打开它、登录、允许 Funnel、重试）。它的“设置”按钮设定朋友怎么进来（Funnel、Serve 或普通 http）、画质、有人卡住时是否所有人一起等（“等所有人”或可选的“60 秒规则”）、电影文件夹、谁能打开电影、OpenSubtitles 账号，以及高级选项里的端口、种子上传上限、STUN 服务器和新的房间密钥。这些保存在 `data/settings.json`。保存会让服务器重启几秒钟（正在放的电影会关闭；页面自己重新连接）。在 `.env` 里设的值优先，并在页面上显示为锁定。只有主持人的电脑能看到这张卡片和设置。走 Funnel 时，连接方式下面的“测一下链路”会从房间自己的公开链接下载 24 MB，像朋友那样经过 Tailscale 的中继（名字用 Cloudflare 的公共 DNS 查询，因为在这台电脑上它指向 tailnet 内部），然后给出类似“≈ 7.4 Mbps 经 Funnel：1 位朋友时电影最高 ≈ 6.2 Mbps，2 位朋友时 ≈ 3.1 Mbps”的结果。走 Serve 时每位朋友有自己的路径，所以没有这个测试。

![左边是主持人的分享、电影和字幕卡片，带朋友链接、二维码、电影文件夹、双字幕时间控制、OpenSubtitles/AI 翻译和自动对齐；右边是设置对话框，带 Funnel、Serve 和普通 http 模式、画质、卡住规则、电影文件夹和 OpenSubtitles。](docs/images/share-and-settings.png)

**用 Tailscale Serve 走 HTTPS：**Tailscale 运行时，`run.py` 会启动 `tailscale serve`（Serve 是 Tailscale 在 tailnet 内部提供 HTTPS 的功能），给朋友一个 `https://….ts.net` 链接；浏览器只在安全页面上打开摄像头和麦克风。先在 [Tailscale 管理控制台](https://login.tailscale.com/admin/dns) 里打开 MagicDNS 和 HTTPS Certificates（如果缺了什么，`tailscale serve` 会打印一个启用链接）。电脑的名字会出现在公开的证书日志里，所以如果名字里有个人信息，先改名。Serve 随 `run.py` 一起停止。之后服务器只监听这台电脑，所以旧的 `http://100.x.y.z:8000` 链接不再可用。在设置里选“普通 http”（`.env` 里 `TAILSCALE_SERVE=0`），或者没有 Tailscale 时，你得到的是和以前一样的普通 http 链接（Windows 会为 Python 请求防火墙许可）。

**给你的朋友：**他们安装 Tailscale，你在 Tailscale 管理控制台里邀请他们加入你的 tailnet（免费个人版允许 6 个用户）。只共享这台电脑就够看电影了，但这样两位朋友之间没法互相通摄像头和语音。然后他们打开链接，输入名字，按“加入”。

**朋友不用装 Tailscale（Funnel）：**在设置里选“任何有链接的人（Funnel）”（`.env` 里 `TAILSCALE_FUNNEL=1`），`run.py` 改为启动 `tailscale funnel`：同样的 `https://….ts.net` 链接，但对整个互联网开放，所以朋友只需要一个浏览器。第一次时，`tailscale funnel` 会打印一个链接，用来为这台电脑允许 Funnel；分享卡片把它显示为一个“允许”按钮。这时链接里的密钥就是房间唯一的锁，所以只发给你一起看的人。语音和摄像头会借助 Cloudflare 的免费 STUN 服务器穿过家用路由器找路；在有些网络上（严格的公司网络或移动网络）它们可能还是连不上。电影经过 Tailscale 的中继服务器，中继有 Tailscale 未公布的带宽上限。一次测量中，家里上传本身约 30 Mbps 时，经 Funnel 到达观看者的约 7–8 Mbps，所以 5–6 Mbps 以内的文件播起来舒服。画质设为“自动”（默认）时，更重的文件因此会在 Funnel 上转换成 4.5 Mbps（见“上传带宽”）。每位经 Funnel 进来的朋友都通过同一个中继拉自己的一份，所以在“自动”下，流还会分到 6 Mbps 预算里的一份（`FUNNEL_BUDGET_KBPS`）：两位朋友每人 3 Mbps，三位每人 2 Mbps，永不低于 1.5 Mbps；如果一个 H.264 文件的几份副本加起来超过预算，它会被转换而不是原样发送。在这台电脑上的主持人不算在内。电影以打开时房间里的朋友人数为准。播放中途有更多人加入时，流不会自己重启（所有人的电影都会停几秒）：主持人和联席主持人会收到一条通知（“现在有 3 位朋友经 Funnel 观看：电影在 2.0 Mbps 时更合适。现在重新编码吗？”），带一个按钮，在房间所在的位置重启它。每出现一个新的、更高的人数，只问一次；朋友离开时什么都不问，下一次跳到转换部分之外（或下一部电影）时，更好的画质就回来了。媒体卡片随后会说明码率为什么更低（比如“4.0 Mbps → 2.0 Mbps · 为 3 位朋友”）。

## 用法

1. **打开一部电影：**自己的文件，按“浏览…”在主持人电脑上打开的文件对话框里选，或者把完整路径输入“这台电脑上的文件路径”再按“打开文件”（出于安全，两者只出现在主持人的电脑上）。设了电影文件夹时（设置 → 电影文件夹，或 `.env` 里的 `LIBRARY_DIRS`），它的视频会列在“电影文件夹”下面，带搜索框；点一下就打开。种子的话，粘贴磁力链接，按“添加种子”；如果里面有多个视频，从列表里选一个。种子不会整包下载完才播放：只下选中的文件，先下开头和结尾（容器的头和索引），然后按播放顺序下，所以头几秒到了电影就开始。电影打开期间，舞台会用进度条显示每一步，种子还会显示节点、速度和已经下到了多少；等待中的按钮会显示转圈。那里的“取消”可以停掉一个挂住的打开过程（没人做种的种子可能等节点等上几分钟），打开另一部电影会替换掉还在打开的那部；此前正在放的电影无论如何都继续。**多条音轨**（配音和原声）：媒体卡片会显示一个“声音”选项；它为所有人切换声音，流从房间所在的位置重新开始。**磁盘空间：**从种子打开的电影会下载到这台电脑上并越堆越多；设置 → 存储显示它们占了多少，“清理”会删掉除正在放的那部之外的全部。种子播放期间，主持人在媒体卡片的下载条下面还有“🗑 删除其他的（6 GB）”和“📂 打开文件夹”。**剧集：**当电影是某个整季种子、电影文件夹或（对主持人而言）这台电脑上某个文件夹里的一集时，媒体卡片会显示“下一集：S01E05 World On Fire”，最后一分钟画面上还会有一张卡片提供它，给有权打开它的人。顺序来自文件名（`S01E05`、`1x05`、`Episode 5`、`E05`、动画的 `- 05`），否则按名字排；样片会被跳过。下一集保留上一集选的声音语言，你的字幕语言照常为它选字幕。**续播：**服务器记住每部电影停在哪里（`data/positions.json`，最近 200 部）；再次打开的电影会暂停在那里，所有人都会看到“已在 42:10 续播”和“从头播放”。看到最后两分钟的电影会被忘掉。**进度条上的画面：**把鼠标悬停在进度条上（或用手指拖动）会显示那一刻的小图和时间，就像视频网站那样。服务器在后台生成它们，电影打开几秒后开始（这里一集 50 分钟的剧约 5 秒，只在显卡上解码关键帧）：这台电脑上的文件立刻生成，种子等完全下载完才生成，插件的网络流从不生成（那等于把整部电影从别人的服务器再读一遍）。它们保存在 `data/thumbs`，保留最近打开的 20 部电影（每部约 0.5 MB）。
2. **浏览：**“浏览”卡片显示来自 [Stremio 插件](https://github.com/Stremio/stremio-addon-sdk/blob/master/docs/protocol.md) 的目录：海报、搜索、季和集，以及插件知道的某部电影或某一集的片源。“打开”为所有人播放一个片源。两个不托管内容的插件是内置的：Cinemeta（目录和详情）和 Public Domain Movies（已过版权期的电影）。主持人可以在“插件”下面用它们的 `…/manifest.json` 地址添加其他插件；它们只保存在那台电脑上，`data/addons.json` 里。那里的“从 Stremio 导入”会添加同一台电脑上 Stremio 桌面应用里已经装好的插件：它从磁盘读 Stremio 的插件列表（Stremio 不需要运行），添加那些有回应的；Stremio 账号本身不会被碰。对于从插件打开的电影，“添加字幕”下面的“搜索插件”会列出这些插件提供的字幕，按电影的 id 和文件哈希匹配。插件不给名字，所以同一语言的多个字幕按插件的顺序编号（#1 通常是匹配得最好的）。添加一个字幕时，如果你还没有主字幕、或主字幕是同一语言，它就成为你的主字幕，这样试下一个对不上的字幕只要点一下；已经添加的会提供“设为主字幕”，删掉的可以重新添加。“这部电影的字幕”下面的列表会标出你的主字幕和第二字幕。长列表保持简短：片源在自己的框里，带搜索框（每个词都要匹配）、插件选择器和画质按钮（4K、1080p、720p、SD，从片源的名字和描述里读出），一次 15 个；插件字幕先显示你自己的语言，一次 8 个。向下滚动到它们时，电影会跟在角落的一个小框里（点一下滚回去，✕ 隐藏它直到你再向上滚动）。在 Chrome 和 Edge 里，全屏旁边的窗口按钮把电影放进它自己的小窗口，置顶在每个应用和显示器之上，字幕、指针和涂画都在里面——也就是画中画。
3. **添加字幕：**在“添加字幕”下面，按语言代码搜索 OpenSubtitles（比如 `zh,en,ru`），或者上传一个 `.srt/.ass/.vtt` 文件。旧编码比如土耳其语的 `cp1254` 和俄语的 `cp1251` 会自动修正。**没有你的语言？**搜索下面的“用 AI 翻译”用语言模型翻译房间里的一条字幕（先译英文那条）：在设置 → 字幕自动翻译里选服务商。AI 模型理解上下文：DeepSeek、Claude、Gemini、Kimi、OpenAI、OpenRouter，或者用 Ollama、LM Studio 在这台电脑上跑的模型（免费，文本留在这台电脑上）；其他会说 OpenAI 或 Anthropic 协议的放在“自定义”下面。翻译服务逐行翻译，没有电影的上下文，大多有免费额度：Microsoft Translator（Azure 免费版每月约 200 万字符，约 30–40 部电影）、DeepL（每月 50 万，非常好）、Google Cloud Translation（每月 50 万，需要绑计费账号）、LibreTranslate（开源，在这台电脑上，不用账号）和 MyMemory（不用账号，每天 5000 字符，留邮箱每天 50000：适合短试）。列表会说明哪些需要账号。Google 翻译的非官方免费地址是故意不收的：用它违反 Google 的条款。“列出模型”向服务商询问它有哪些模型，“试一下”翻译两行。只有带编号的文本行会发出去，没有时间戳；先发一份电影简介（人物、谁对谁用敬语），然后分块发台词。一部电影要一两分钟，所有人都能看到进度，译文加入每个人的列表并保存下来，所以同一部电影永远不用付两次钱。一部电影的花费从约两美分到约一美元，取决于模型。默认只有主持人和受信任的朋友能发起，因为主持人付钱。背后的计划：[docs/altyazi-ceviri-plani.md](docs/altyazi-ceviri-plani.md)（土耳其语）。**文件内部的字幕**（MKV 的文本轨，比如动画的“Multi-Subs”版本）会自己加入列表，标着“在文件里”，与文件同步：这台电脑上的文件立刻加入，种子等下载完成后加入（它们散布在整个文件里）。图形字幕（蓝光 PGS）没法转成文本，插件的网络流也不会为它们再读一遍。
4. **选你自己的字幕：**上传的字幕进每个人的列表，但每位观看者选自己屏幕上显示什么。“主字幕”是底部的大号白字。“第二字幕”是可选的，显示在它上方一行较小的黄字，用来同时看两种语言（你看中文 + 英文，朋友看俄文 + 英文）。字号和高度也是个人的，时间偏移也是，而且每条字幕各自保留自己的偏移：为另一个版本做的俄文字幕可能早 2 秒，土耳其语那条晚 1 秒，你给一条字幕的偏移下次选它时还在。**自动对齐：**在“这部电影的字幕”下面的列表里，“自动对齐”把为另一个版本做的字幕贴合到一条与文件匹配的字幕上（文件自己的字幕，或按文件哈希匹配的，会先被提供；其他任何一条也可以选）。台词何时开始何时结束与语言无关，所以俄文字幕可以对齐到土耳其语字幕上。它找出平移量、帧率变化（25 → 23.976 之类）和某个版本里剪掉的一场戏（两部分各有自己的平移），用一两秒，把结果作为一条新字幕加入每个人的列表（“Russian · OpenSubtitles #1 · 已对齐”）；旧的那条保留。两条看起来不像的字幕不会被对齐。这是在 Python 里只对字幕本身做的；对齐到电影的声音是后面的事。谁能发起：和翻译一样。要找偏移量，字幕偏移旁边的“对齐”会在聊天的位置打开它的台词（宽屏上在电影旁边，手机上在电影下面）：搜索一句有辨识度的台词（比如一个名字），听到它时点它，或者先按“刚听到了”再选台词。一句台词移动整条字幕；第二句离它至少 10 分钟远的，还能修正为另一种帧率做的字幕（25 → 23.976 之类），否则它会越漂越远。电影从不为它停下，别人的字幕也不变。偏好的语言会被记住，所以新电影里那个语言的字幕会自动选中。
5. **指针和戳一下：**每个人的指针显示在视频上方，是一个带眼睛的球、他们的名字和颜色（4 秒不动就淡出）。点击视频让你的球闪一下，发出一圈波纹，并为所有人播放一声短音，音高由颜色决定。右边的铃铛关掉声音。同一次点击为所有人播放或暂停电影；双击进入全屏而不暂停；有人暂停时，其他人在画面顶部看到是谁暂停的。在加入界面你选自己的颜色和一只动物（猫、熊、兔子、狐狸、熊猫、老鼠、狗，或者普通的球）：你的球，以及摄像头关着时你的小窗，都戴着它的耳朵和口鼻，你说话时眼睛闭成开心的弧线。颜色按钮之后可以改这两样。
6. **涂画：**用右边的画笔（`d`）为所有人在视频上画；笔画实时出现，不管屏幕大小都落在电影的同一个位置。电影播放时，笔画几秒后淡出；暂停时，它们留着。画笔下面的橡皮（`e`）为所有人擦掉它经过的那部分任何人的涂画；它旁边的选项切换为拿掉它碰到的整条线。颜色按钮改你的颜色（球和画笔），垃圾桶清除所有人的涂画。
7. **语音：**时间旁边的麦克风按钮（`Ctrl+D`）开关你的麦克风；它默认关闭，红色表示关闭。声音直达其他人，不经过服务器。关闭真的会释放麦克风（标签页上的红点消失），你的名字旁边会出现一个划掉的麦克风。谁在说话，谁就以自己的颜色发光，在顶部和他的球上，电影会安静一会儿。按钮旁边的箭头选择麦克风并关掉那个效果。点顶部某人的名字，设定你听他有多响。在扬声器回声测好之前，用耳机。朋友需要 HTTPS 链接（见“安装”）；浏览器不会在普通 http 上打开麦克风。
8. **摄像头：**摄像头按钮（`Ctrl+E`）工作方式相同；关闭会熄灭摄像头灯。只要有人开着摄像头，视频右上方就会出现小窗，不缩小电影：开着摄像头的人的画面，其他人的彩色球，你自己的画面镜像在底部。它们在全屏里留着；手机上沿顶部排成一行。按钮旁边的箭头选择摄像头，隐藏你自己的小窗或所有小窗。点击一个开着的摄像头，它在画面上方放大显示（再点一次、✕ 或 `Esc` 让它变小）；拖动它来移动，拉它的右下角让它变大或变小，它会留在你放的位置（全屏里和下次也是）；点击一个没开摄像头的人，或者右键任何小窗，设定那个人的音量。小窗很多、画面又矮时，它们变小而不是被切掉。把小窗拖到任何角落；它们角上的小按钮让它们变小。一个摄像头最多向每位观看者发送约 0.5 Mbps。
9. **加入之前：**加入界面有同样的麦克风和摄像头按钮，带预览和电平表，像 Meet 里那样；那里开着的，加入时就开着。两者都默认关闭。
10. **信任一位朋友：**主持人可以点顶部朋友的名字，按“让他们打开电影文件夹”。朋友随后也能看到“电影文件夹”列表，能从中为所有人打开电影，但不能输入路径、够到磁盘上的其他文件或改动插件。他们的名字旁边会出现一个小的“受信任”标签；同一位置的“收回”结束它。这份信任属于朋友的浏览器，所以连接断了也还在，一直持续到应用重启。任何有链接的人都能打开种子和插件片源、关闭电影；在设置里选“只有你和你信任的朋友”（`.env` 里 `MEDIA_CONTROL=trusted`）时，只有主持人和受信任的朋友可以。同一个框里有“移出房间”：给某个地方还开着的页面，或者手机上没走完流程的条目（那些显示为“?”）。被移出的页面回到加入界面，不会自己重新连接；在那里再次加入就回来了。
11. **共享屏幕：**摄像头旁边的屏幕按钮共享一个窗口、一个浏览器标签页或整个屏幕，浏览器提供时带声音（Windows 上的 Chrome 和 Edge）。共享的屏幕盖住所有人的电影，电影暂停到共享结束；指针和画笔在它上面也能用。一次一个屏幕。主持人和受信任的朋友立刻共享；其他人先选要共享什么，然后等待，主持人（或一位受信任的朋友）看到“……想共享他们的屏幕”，带“允许”和“拒绝”。在此之前什么都不发送，没有答复的话请求 30 秒后失效。如果已经有人在共享，允许新的共享会结束他们的。主持人可以从顶部的名字停掉任何人的共享。画面直达其他人，像摄像头一样（不经过 Funnel）。屏幕按钮旁边的箭头设定共享者的画质：自动（每位观看者最高 4 Mbps；链路或处理器跟不上时，动作保持流畅、画面变糊）、高（最高 10 Mbps；画面保持清晰，改为掉帧）或低（最高 720p 和 1.5 Mbps）。同一菜单显示实时的画面大小、帧率和码率，以及是链路还是处理器在拖后腿；有 DRM 保护的网站（Netflix 之类）在共享里显示为黑屏。
12. **聊天：**宽屏上聊天是电影右边的一列，和电影一样高；手机竖着拿时它是电影下面的一个框。✕ 关闭它，控制条里的气泡（`c`）把它带回来。全屏里、小窗口里和中间尺寸的屏幕上（平板、横着的手机），同样的聊天改为在视频左下方打开，用气泡或 `c`；在那里 `Esc` 关闭它。回车发送。关闭期间，新消息在同一个角落显示几秒，按钮上的数字数着它们；控制条隐藏时左下角留一个小点，你在别的标签页时标签标题显示数量。最近 100 条消息等着后来加入的人；它们只活在主持人电脑的内存里，应用重启就没了。每条消息最多 500 个字符，连发五条后要短暂等待。网址（http 和 https）变成在新标签页打开的链接；长的在中间缩短，悬停时显示完整地址，复制的也是完整的。
13. **在手机上：**顶栏保持一行（名字横向滚动），通知在底部，电影播放时涂画工具随控制条一起隐藏。横过来时，电影占满屏幕高度。在 iPhone 上，网页没法全屏，全屏按钮让电影填满窗口。房间播放期间，屏幕不会变暗或锁定（在 HTTPS 链接上）。锁屏、通知和耳机按钮显示电影的名字，并为整个房间播放、暂停和快进/快退 10 秒，就像页面上的按钮一样。
14. **连接断开：**页面自己重新连接房间，链路只是安静一会儿时也一样（25 秒没收到服务器答复），并回到电影所在的位置；断掉的语音和摄像头连接（Wi-Fi 切换、笔记本睡眠）会自己重建。
15. **快捷键：**空格播放/暂停，← → 10 秒，`f` 全屏，`m` 电影静音，`d` 画笔，`e` 橡皮，`c` 聊天，`Ctrl+D` 麦克风，`Ctrl+E` 摄像头，`Esc` 关掉画笔、聊天或放大的摄像头。点击视频播放或暂停。触摸屏上，点视频只是显示控制条；为所有人暂停要用按钮。在小画面上快速双击进入全屏，落在哪里都行。全屏里在左四分之一或右四分之一双击，为房间快退或快进 10 秒，紧接着的更多点击累加（20、30 秒）成一次跳转；中间双击回到小画面。

界面有土耳其语、英语和俄语。

## 快速测试

在一台电脑上，用两个浏览器窗口：

1. 在项目文件夹里生成一个测试视频。它长 2 分钟，把当前秒数显示为一个大数字，并且像种子文件一样有 H.264 视频和 AC3 5.1 音频：
   ```powershell
   ffmpeg -f lavfi -i testsrc=size=1280x720:rate=24 -f lavfi -i "sine=frequency=440" -t 120 -c:v libx264 -g 48 -pix_fmt yuv420p -af volume=0.1 -c:a ac3 -ac 6 samples\test-video.mkv
   ```
2. 用 `.\.venv\Scripts\python run.py` 启动，打开“Bu bilgisayardan”（这台电脑）链接，输入你的名字，按“加入”。
3. 按“浏览…”选 `samples\test-video.mkv`，或者把它的完整路径粘贴到“这台电脑上的文件路径”。在文件资源管理器里你可以右键文件选“复制为路径”；引号没关系。
4. 在无痕窗口里打开同一个链接，用另一个名字加入。
5. 在“添加字幕”下面，第一个窗口上传 `samples\test.tr.srt`、语言填 `tr`，第二个窗口上传 `samples\test.ru.srt`、填 `ru`。两者都用旧编码（cp1254 和 cp1251）；土耳其语和俄语字母应该正确显示。
6. 按播放。字幕里的秒数应该和屏幕上的大数字对上，两个窗口应该停在同一帧。试试跳转、暂停和 ±0.5 偏移。
7. 在一个窗口里把鼠标移到视频上：另一个窗口显示一个带你名字和颜色的球。点击：球闪一下，两个窗口都播放一声。按 `d` 画；笔画出现在另一个窗口的同一位置。

真实种子可以用 Sintel，Blender 基金会开放许可（CC BY）的电影：

```
magnet:?xt=urn:btih:08ada5a7a6183aae1e09d831df6748d566095a10&dn=Sintel&tr=udp%3A%2F%2Fexplodie.org%3A6969&tr=udp%3A%2F%2Ftracker.coppersurfer.tk%3A6969&tr=udp%3A%2F%2Ftracker.empire-js.us%3A1337&tr=udp%3A%2F%2Ftracker.leechers-paradise.org%3A6969&tr=udp%3A%2F%2Ftracker.opentrackr.org%3A1337&tr=wss%3A%2F%2Ftracker.btorrent.xyz&tr=wss%3A%2F%2Ftracker.fastcast.nz&tr=wss%3A%2F%2Ftracker.openwebtorrent.com&ws=https%3A%2F%2Fwebtorrent.io%2Ftorrents%2F&xs=https%3A%2F%2Fwebtorrent.io%2Ftorrents%2Fsintel.torrent
```

## 上传带宽（每位观看者）

需要的上传 ≈ 文件的码率 × 1.3。如果你不知道码率：2 小时的电影，文件大小（GB）× 1.1 ≈ Mbps。

| 片源 | 码率 | 舒服的上传 |
|---|---|---|
| 紧凑的 1080p（2 小时电影，2-3 GB） | 2.5-3.5 Mbps | 5 Mbps |
| 1080p WEB-DL（4-7 GB） | 5-8 Mbps | 8-10 Mbps |
| 1080p BluRay 压制（8-12 GB） | 9-14 Mbps | 15+ Mbps 或转换 |
| 手机录制（1080p） | 约 15-20 Mbps | 转换 |
| 转换后的流（`TRANSCODE_KBPS=5000`） | 5 Mbps | 8 Mbps |

两位观看者乘以二。上传慢时，在设置 → 画质下面选“手动限制”（比如 6 Mbps；`.env` 里 `MAX_COPY_KBPS=6000`）：更重的文件随后自动转换。SDR 的 HEVC/x265 视频（Main 或 Main 10，最高到 `MAX_HEIGHT`）在房间里每个人的浏览器都能播时，也不用重新编码就发送（`hvc1`）；如果一个不支持的浏览器加入（或者某个浏览器解码失败），播放立刻切换到转码（他们离开后的下一次跳转之前）。HDR 的 HEVC 和 4K 文件会被转换；转换后的流最多拿到源视频码率的两倍（至少 1.5 Mbps），永不超过 `TRANSCODE_KBPS`：一集 1.1 Mbps 的 x265 变成 2.2 Mbps，而不是 4.5；媒体卡片两个都显示（比如“1.2 Mbps → 2.2 Mbps”）。转换时有能用的显卡就用显卡（NVIDIA、Intel 或 AMD；启动时试一会儿，否则用 CPU）；媒体卡片会说明用的是哪个。一次测量中，NVENC 用的 CPU 时间是 `libx264` 的三分之一，耗时一半。`VIDEO_ENCODER` 可以手动指定一个。

显卡能解码源时也负责解码（NVIDIA 卡用 NVIDIA 的解码器，否则用 Windows 的 D3D11 解码器，Mac 上用 VideoToolbox；Linux 在 CPU 上解码）。这对 4K HEVC 10-bit 电影最重要：一次测量中，20 秒 4K HEVC 的 CPU 时间从 30 秒降到 6.7 秒。HDR 电影（HDR10、HLG、杜比视界）被转换成正常颜色，否则它们在普通屏幕和浏览器里看起来灰蒙蒙、发白：在显卡上用 libplacebo（Vulkan；它也读杜比视界），没有 Vulkan 卡时在 CPU 上用 zscale（1080p 画面约占 2–3 个 CPU 核心）。全部由显卡做时，一部 4K 杜比视界电影以 4 倍实时速度转换，用约五分之一个 CPU 核心。一切在启动时试一次；如果显卡在真实电影上失败，那部电影自己回退到 CPU。媒体卡片显示“HDR → 正常颜色”。`HW_DECODE` 和 `HDR_TONEMAP` 可以关掉这些或手动选一个。

## 设置（.env）

这些大多在设置页面上。`.env` 供开发者和其余的用；在那里设的变量胜过页面。

| 变量 | 默认 | 说明 |
|---|---|---|
| `PORT` | 8000 | Web 服务器端口 |
| `TAILSCALE_SERVE` | 1 | Tailscale 运行时经 Tailscale Serve 的 HTTPS 链接，0 = 普通 http 链接 |
| `TAILSCALE_FUNNEL` | 0 | 1 = 经 Tailscale Funnel 的 HTTPS 链接，对互联网开放：朋友不需要 Tailscale |
| `LIBRARY_DIRS` | – | 电影文件夹，用 `;` 分隔（比如 `D:\Films;E:\Series`）：它们的视频列在“电影文件夹”下面，供主持人和受信任的朋友看 |
| `MEDIA_CONTROL` | everyone | `trusted` = 只有主持人和受信任的朋友能打开和关闭电影 |
| `BUFFER_WAIT` | wait | `skip` = 可选的 **60 秒规则**（20 秒后让房间继续，并忽略卡住 60 秒） |
| `ADDONS_BUILTIN` | 1 | 0 = 不要内置插件（Cinemeta、Public Domain Movies），只用手动添加的 |
| `ADDONS_STREMIO` | 0 | 1 = 启动时，在还没有手动添加任何插件时，导入这台电脑上 Stremio 里装好的插件 |
| `AI_PROVIDER` | deepseek | 字幕翻译：`deepseek`、`claude`、`gemini`、`kimi`、`openai`、`openrouter`、`ollama`、`lmstudio`、`custom`，或一个服务：`deepl`、`microsoft`、`google`、`libretranslate`、`mymemory` |
| `AI_API_KEY` | | 服务商的密钥（这台电脑上的 Ollama、LM Studio 或 LibreTranslate 不需要；MyMemory 可选填邮箱地址）；没有它翻译保持关闭 |
| `AI_MODEL` | 服务商的 | 比如 `deepseek-flash`、`claude-opus-5-5`；Microsoft 的话，是 Azure 资源的区域 |
| `AI_BASE_URL`、`AI_PROTOCOL` | 服务商的 | 供 `custom` 用：地址和协议（`openai`、`anthropic` 或某个服务） |
| `AI_TRANSLATE` | trusted | `everyone` = 房间里任何人都能发起翻译 |
| `STREMIO_DATA_DIR` | – | Stremio 存放数据的地方，如果不在常见位置（它的 `Local Storage\leveldb` 文件夹或它周围的文件夹） |
| `ICE_SERVERS` | – | 逗号分隔的 `stun:` 地址，供语音和摄像头用；空 = 只有观看者自己的地址（经 Tailscale），走 Funnel 时用 Cloudflare 的 STUN |
| `TORRENT_UPLOAD_LIMIT` | 64 | 种子上传上限（KB/s），0 = 不限 |
| `MAX_COPY_KBPS` | 0（Funnel 上 5500） | 高于此值的直拷文件（H.264 / SDR HEVC）会被转换，0 = 永远原样 |
| `TRANSCODE_KBPS` | 5000（Funnel 上 4500） | 转换后流的目标码率（源较轻时更低：其视频码率的两倍，至少 1500） |
| `FUNNEL_BUDGET_KBPS` | Funnel 上“自动”画质时 6000，否则 0 | 仅 Funnel：中继给所有朋友的总量；一条流按他们的人数分到一份（至少 1500），0 = 不分 |
| `VIDEO_ENCODER` | auto | 转换用的编码器：`auto` = 有能用的显卡就用显卡的（`h264_nvenc`、`h264_qsv`、`h264_amf`），否则 `libx264` |
| `HW_DECODE` | auto | 转换时解码源：`auto` = 显卡能用就在显卡上（`cuda`、`d3d11va`、`videotoolbox`），`off` = 在 CPU 上，或一个 ffmpeg `-hwaccel` 名字 |
| `HDR_TONEMAP` | auto | HDR 电影转正常颜色：`auto` = `libplacebo`（显卡）能用就用它，否则 `zscale`（CPU）；`off` 不转换就发送 |
| `MAX_HEIGHT` | 1080 | 转换时的最大高度 |
| `AUDIO_FILTER` | dynaudnorm=f=500:g=15 | 拉平响亮和安静的部分；留空关掉 |
| `OPENSUBTITLES_API_KEY` | – | 在 [opensubtitles.com/consumers](https://www.opensubtitles.com/consumers) 获取 |
| `OPENSUBTITLES_USERNAME` / `_PASSWORD` | – | 免费账号每天允许约 20 次字幕下载 |

ffmpeg 超前播放超过 10 分钟后，种子下载会自己慢下来，免得在同一条连接上和发给朋友的流抢带宽。

## 已知限制

- 一个房间，一部电影。房间由链接密钥保护。
- 只有杜比视界的电影（profile 5，没有 HDR10 基础层）只有用 libplacebo（Vulkan 显卡）时颜色才对；在 CPU 上它不转换就发送。那种情况优先选 HDR10 版本。
- iPhone 上字幕不在全屏里显示（Safari 只能让视频本身全屏）；横屏非全屏观看。
- DRM 平台（Netflix 等）在这种模式下不支持；给它们用的浏览器扩展在路线图上。
- 下载的种子留在 `data/torrents`，直到设置 → 存储里的“清理”（或种子下载条下面的“删除其他的”）。

## 法律说明

Co-Watch 不提供、不托管、不分发任何内容。它是为你自己的文件、或你有权观看和分享的内容做的。种子支持是为协议本身；用种子下载有版权的内容会让你的 IP 地址在 swarm 里可见，而且你观看时也在上传。Co-Watch 说 Stremio 插件协议；它附带的唯一插件不托管内容（Cinemeta 供目录和详情，Public Domain Movies 供已过版权期的电影）。你添加哪些其他插件是你自己的选择和责任。用户对自己如何使用它负责。

## 开发

```bash
pip install -r requirements-dev.txt
python -m pytest                      # media tests run too when ffmpeg is installed
python -m playwright install chromium # once, for the browser tests
python tests/e2e/two_viewers.py       # sync, subtitles, pointers, pokes, pen, chat; --headed to watch
python tests/e2e/voice_camera.py      # voice and camera
python tests/e2e/film_file.py         # subtitles and sound tracks inside a file, storage
python tests/e2e/slow_link.py         # a viewer with a slow link (about six minutes)
python tests/e2e/next_episode.py      # the next episode and resuming
python tests/e2e/hevc_copy.py         # direct HEVC copy and live transcode fallback
python tests/e2e/setup_wizard.py      # the first-run setup wizard and the tour
```

每个浏览器测试启动自己的服务器和测试视频，打开 Chromium 窗口。`two_viewers.py` 检查同步、每位观看者自己的字幕、指针落在另一种屏幕尺寸上黑边画面的同一位置、戳一下的声音、锁屏按钮（Media Session）和保持屏幕常亮、画笔和清除、聊天和它的链接，以及一部手机（电影下面的聊天、矮画面上方一排的涂画工具栏、没有全屏时舞台填满窗口）。GitHub Actions 每次推送都在 Windows 和 Linux 上运行 `pytest`。`voice_camera.py` 以经 Tailscale Serve 进来的朋友身份加入，检查语音、摄像头小窗、第三位观看者从预览加入，以及连接自己重建（用 Chromium 的假摄像头，和合成语音作麦克风）。`film_file.py` 打开一个带两条音轨和两条内部字幕的视频，检查字幕加入两个窗口的列表、其中一条的平移副本为两者对齐回去、切换声音到达两者、设置的存储部分，以及主持人的种子按钮。`slow_link.py` 把一位观看者的页面限速到 5 Mbps 电影的码率以下，数房间停了多少次，检查（启用可选的 60 秒规则时）房间没等的那位观看者不会在一分钟内再让它停下，并且没有画面变黑。`next_episode.py` 打开文件夹里两集中的第一集，从电影卡片和结尾附近的卡片为两个窗口移到第二集，再次打开第一集检查它在停下的地方续播。`hevc_copy.py` 在 Chrome/Edge 里打开一个 x265 文件（两者都没装就跳过），检查 HEVC 直拷和跳转，然后加入第三位没有 HEVC 支持的 Chromium 观看者，验证实时转码回退，以及他们离开后跳转时回到直拷。`setup_wizard.py` 走完安装向导，用一个假装的 Tailscale（登录，然后运行），保存一个字幕密钥，加入后跟随导览。

在浏览器控制台里，`cowatchDebug()` 显示同步数值（电影时间、预期位置、漂移）。

布局：`server/`（FastAPI：房间、同步、媒体、字幕、指针和涂画、语音和摄像头信令、插件），`torrent-helper/`（Node：磁力链接 → HTTP 流），`web/`（客户端；hls.js 和二维码生成器在 `web/vendor`）。

## 后续阶段

2. 字幕自动化：语言偏好回退链、对齐到电影的声音（对齐到另一条字幕已完成）、两遍 LLM 翻译。
3. 只用链接加入（DataChannel + TURN），码率不合时自动转换。
4. 语音和摄像头已经有了；要用真实设备试：扬声器回声、手机、经 Tailscale 的两台电脑。
5. 双向种子同步和给 DRM 平台用的扩展。

## 许可证

[GNU AGPL v3.0](LICENSE) 或更新版本。简而言之：你可以使用、修改和分享它；如果你通过网络向他人提供修改过的版本，你也必须把它的源代码分享给他们。这就是应用的加入界面链接到源代码的原因。

`web/vendor/hls.light.min.js`：[hls.js](https://github.com/video-dev/hls.js)，Apache-2.0（`web/vendor/hls.js.LICENSE`）。
`web/vendor/qrcode.js`：[qrcode-generator](https://github.com/kazuhikoarase/qrcode-generator)，MIT（`web/vendor/qrcode.js.LICENSE`）。
