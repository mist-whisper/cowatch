# 同映（CoWatch）

**简体中文** · [English](README.en.md) · [Türkçe](README.tr.md) · [![tests](https://github.com/mist-whisper/cowatch/actions/workflows/tests.yml/badge.svg)](https://github.com/mist-whisper/cowatch/actions/workflows/tests.yml)

和不在身边的朋友同一时间看同一部电影，字幕各选各的。你看中文 + 英文，朋友看俄文 + 英文，互不干扰。

本项目复刻自 [erkinavcii/CoWatch](https://github.com/erkinavcii/CoWatch)，中文版品牌名为同映，增加了简体中文界面、安装程序和控制台汉化。

![两个人同一时刻看同一部电影：左边中文和英文字幕，旁边是聊天；右边俄文字幕。两边都能看到对方的指针和画笔圈出的圆圈。](docs/images/two-viewers.png)

- **字幕各选各的**：每人选一种主字幕语言，还可以再加一种第二字幕语言；电影进度对所有人同步。
- **原画质，片子在自己电脑上**：放映员的文件或种子，浏览器能播就原样推流，不重新编码（走 Funnel 时太重的文件会压到适合带宽的大小）。不用上传，不用注册账号，不用租服务器。
- **发个链接就能看**：用 Tailscale Funnel（Tailscale 把本机服务公开到公网的功能），朋友那边只需要一个浏览器。
- **一起看的氛围都在**：语音、摄像头、共享屏幕、聊天，画面上还有指针和画笔，落在每块屏幕的同一个位置。
- **Stremio 插件**：目录、片源、字幕可以来自你自己选的插件（Stremio 是流媒体播放器，插件生态提供片目目录和来源）。内置的插件都不托管内容。

第一阶段（MVP）做的就是这一件事：自己的视频文件或种子原画质推流（不重新编码），各自在浏览器里同步播放，字幕各选各的，还能双字幕同看。

## 工作原理

```
本地文件 ────────────────────────────────────┐
磁力链接 ──> torrent helper (Node, webtorrent) ──┴──> ffmpeg（视频直拷，音频 AAC 立体声）──> HLS
                                                                                               │
           房间 + 同步服务器 (FastAPI, WebSocket) <──── play/pause/seek ──── 浏览器 (hls.js)
```

- 所有人播的是同一条 HLS 流，各自在浏览器里播放。这不是共享屏幕，画质不打折。
- 同步以服务器为准，服务器记着三样东西：`playing`、`position`、`updatedAt`。谁的进度漂移超过 1 秒，直接跳回；漂移在 0.1 到 1 秒之间，播放速度悄悄变 5%，慢慢追上。
- 某个人的画面停住、不再出新帧（黑屏），而电影还在往前走：4 秒后他的页面自动跳回房间的进度；一分钟内再出现，整条流重新加载。电影本身的暗场不会误判，暗场里新帧照常一帧帧出来。页面还会每隔几秒上报自己画面的亮度：同一时刻别人画面正常、只有他是黑的，也按黑屏处理，同样自动修复。真暗场对所有人都是暗的。片子还没加载出来的页面不算黑屏（慢链路上第一段可能要等一分钟），等满一分半再说，不急着重连。播放器错误、黑屏（附缓冲、帧数等播放器数据）、每次等慢观众的记录（谁、在哪、等了多久），都写进放映员电脑的 `data/playback.log`，带名字和电影时间。
- 有人缓冲卡住，房间就停在他停下的地方，等他缓冲够 3.5 秒，大家一起继续。片子完全没开始加载的人也一样：新片的第一段还没到，或跳转之后链路又慢，3 秒后按卡住处理，免得他屏幕还黑着、房间已经往前走了。两分钟内再卡，下次要多攒一点才继续（10 秒，再下次 20 秒）。慢链路这样换来几次长停顿，好过很多次短停；安稳两分钟，档位降回去。默认**没人掉队**：所有人等卡住的人追上，只有连接彻底断掉的人才退出、不再拖住其他人。也可以在设置 → 有人卡住时打开 **60 秒规则**（或 `.env` 里 `BUFFER_WAIT=skip`）：卡住超过 20 秒的人不再拖住房间，接下来 60 秒也不能暂停房间，缓冲好了自己跳回来。
- **谁的链路跟得上，一眼能看出来**：每个播放器测自己片段到达的速度，每 10 秒报给其他人。鼠标悬停或点顶部的名字，能看到类似“3.1 Mbps · 电影 4.7 Mbps”的数字；链路低于电影码率的 1.2 倍，名字下加红线。同一人五分钟内卡三次，放映员和副放映员会收到通知，写清他的链路多快、电影需要多少，还附一个“降低画质”按钮（打开设置 → 画质）；走 Funnel 时另有“改用 Tailscale Serve”。十分钟内不重复通知同一个人。
- 字幕不烧进画面。每个浏览器按电影时钟画自己选的字幕（`film time = video.currentTime + streamStart`），偏移（±ms）、字号、高度都只影响自己。ASS/SSA 主字幕默认按原样渲染特效（定位、渐变、卡拉 OK、内封字体），可在字幕设置里关掉回纯文本。字幕声明了字体、文件里却没内封时，渲染器看不到系统字体，字会变豆腐框。把字体文件（如方正黑体_GBK.ttf）放进数据目录的 `fonts` 文件夹（默认 `%APPDATA%\CoWatch\fonts`），同映会把它下发给房间里每个人的浏览器，作默认回退字体；内封字体仍优先。字体只在你的房间里流动，不随安装包分发。
- 字幕按文件的 OpenSubtitles 哈希存（OpenSubtitles 是字幕库网站）。同一部电影再打开，字幕已经在，不管这次是本地文件还是种子。
- 跳到还没准备好的位置，ffmpeg 就从那一点重新开始；种子会把那一段优先下下来。

## 系统要求

| | 谁 | 说明 |
|---|---|---|
| Python 3.10+ | 放映员 | |
| Node.js 22+ | 放映员 | 只有播种子才需要 |
| ffmpeg + ffprobe | 放映员 | 必须在 PATH 里 |
| Tailscale | 放映员 + 观众 | 免费个人版够用 |
| 当前版本的浏览器 | 所有人 | Chrome、Edge、Firefox、Safari |

Windows 快速安装，一行一条：

```powershell
winget install Python.Python.3.12
winget install OpenJS.NodeJS.LTS
winget install Gyan.FFmpeg
winget install Tailscale.Tailscale
```

## 安装

**Windows 安装包**：[Releases 页面](https://github.com/mist-whisper/cowatch/releases/latest)的 `CoWatch-Setup-<version>.exe`，只装给当前用户，不需要管理员权限，ffmpeg 和 Node 都内置，有开始菜单快捷方式和卸载程序。启动后，时钟旁边的托盘里多一个图标，浏览器自动打开房间。托盘菜单能打开房间、复制朋友链接、打开设置、退出；退出时 HTTPS 链接和 torrent helper 一起停。默认以“任何有链接的人（Funnel）”模式启动：朋友不用装 Tailscale，你自己装好就行，分享卡片会一步步告诉你做什么。设置和房间密钥存在 `%APPDATA%\CoWatch`，更新、卸载都不会动它们。安装包没签名，Windows SmartScreen 第一次会拦一下，点“更多信息 → 仍要运行”。有新版本时应用会提醒放映员：每天查一次 GitHub 最新发布，分享卡片和设置里显示“同映 0.4.2 已发布”并附链接，不会自动更新。更新提醒只比较前三位版本号（上游基线），只升 `zh.N` 的中文版小更新不会提醒，需要自己留意 Releases 页面；`UPDATE_CHECK=0` 可以关掉这个检查。当前版本在设置和托盘菜单里能看到。

自己构建安装包：`.\tools\build_windows.ps1`（需要下文的 `.venv`、Inno Setup 6 和 torrent helper 的 npm 包，构建时会下载一次 ffmpeg 和 Node）。`python tray.py` 是从源码跑同一个托盘应用。版本号只写在一处：`server/version.py`，构建脚本从那里读。

正式发布走 GitHub Actions（`.github/workflows/release.yml`）：改 `server/version.py` 里的 `VERSION`，提交，推送同名标签（`git tag -a v0.4.1-zh.3 -m "what changed"`，`git push origin v0.4.1-zh.3`）。版本号规则是 `X.Y.Z-zh.N`，前三位是上游基线，`zh.N` 是中文版构建序号。工作流在 Windows 上打安装包，挂到该标签的发布下；发布还不存在时，用标签的说明文字建一个。

从源码运行（开发者，或其他系统），Windows 上在项目文件夹里用 PowerShell：

```powershell
py -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
cd torrent-helper; npm.cmd install; cd ..
copy .env.example .env      # optional, for developers: settings normally go on the settings page
.\.venv\Scripts\python run.py
```

Python 包都装进项目的 `.venv`。用 `npm.cmd` 不用 `npm`，是避开 PowerShell 的脚本执行策略。没有 `py` 就把第一行换成 `python`。macOS/Linux：`pip install -r requirements.txt`，`cd torrent-helper && npm install && cd ..`，`python3 run.py`。

源码运行时想要桌面快捷方式，运行 `powershell -ExecutionPolicy Bypass -File tools\masaustu-kisayolu.ps1`，桌面上多一个“CoWatch”图标，做一次就够。点它运行的是 `tools\cowatch-baslat.ps1`：Tailscale 没开就启动，服务器没跑就在新窗口启动 `run.py`，然后在浏览器打开房间。端口的读法和 `run.py` 一致，依次找环境变量、`.env`、设置。关浏览器标签页，服务器照常跑；关控制台窗口（或 Ctrl+C）才停，torrent helper 和 Tailscale 链接跟着一起停。

`run.py` 打印两个链接，控制台消息默认中文（系统语言是土耳其语或英语时跟随系统）：

```
本机打开:      http://localhost:8000/?k=KEY
朋友链接:      https://pc.tail1234.ts.net/?k=KEY   <- 把这个发给朋友
```

链接里的密钥就是房间密码，浏览器第一次访问时存成 cookie，密钥本体在 `data/access_key.txt`。设置 → 高级里“生成新的房间密钥”可以换，换完旧链接随即失效。

**安装向导**：第一次启动（安装包或 `run.py` 都算），放映员页面打开一个带进度条的向导：选语言、朋友怎么进来、Tailscale、朋友链接，再加可选的 OpenSubtitles 账号和插件。每一步它自己每隔几秒检查一次：打开 Tailscale 下载页，装好了自动往下走（在 PATH 和常见文件夹里找，装在别处就点“我装在了别的文件夹”手动选 `tailscale.exe`）；登录该点哪里，Windows 上画了个托盘菜单示意；登录完成、链接出来，逐步放行。推荐的插件只限不托管电影的（Stremio 官方的 OpenSubtitles v3；Cinemeta 和 Public Domain Movies 已内置）。最后有光标指一遍链接、设置、浏览、电影、字幕各在哪。任何一步关掉向导都算结束，分享卡片上的“安装向导”按钮能重新打开。

**分享卡片和设置**：放映员页面上有一张“分享”卡片：朋友链接带复制按钮和二维码，下面是 Tailscale 当前状态和下一步该做什么（下载、打开、登录、允许 Funnel、重试）。“设置”按钮管这些：朋友怎么进来（Funnel、Serve 或普通 http）、画质、有人卡住时是否全屋一起等（“等所有人”或可选的“60 秒规则”）、电影文件夹、谁能打开电影、OpenSubtitles 账号；高级选项里还有端口、种子上传上限、STUN 服务器、换房间密钥。设置存在 `data/settings.json`，保存时服务器重启几秒，正在放的电影会关，页面自己重连。`.env` 里写的值优先，页面上显示为锁定。卡片和设置只有放映员的电脑看得到。走 Funnel 时，连接方式下面有“测一下链路”：从房间的公开链接下载 24 MB，像朋友一样绕 Tailscale 中继（域名用 Cloudflare 公共 DNS 解析，因为本机解析指向 tailnet 内部），测完给出类似“≈ 7.4 Mbps 经 Funnel：1 位朋友电影最高 ≈ 6.2 Mbps，2 位 ≈ 3.1 Mbps”的结果。走 Serve 时每位朋友各有各的路径，没这个测试。

![左边放映员的分享、电影、字幕卡片：朋友链接、二维码、电影文件夹、双字幕时间控制、OpenSubtitles/AI 翻译、自动对齐；右边设置对话框：Funnel、Serve、普通 http 三种模式，画质，卡住规则，电影文件夹，OpenSubtitles。](docs/images/share-and-settings.png)

**Serve 模式走 HTTPS**：只要 Tailscale 在运行，`run.py` 就启动 `tailscale serve`（Serve 是 Tailscale 在 tailnet 内部提供 HTTPS 的功能），朋友拿到 `https://….ts.net` 链接。摄像头和麦克风浏览器只在安全页面放行，这一步省不掉。事先在 [Tailscale 管理控制台](https://login.tailscale.com/admin/dns) 打开 MagicDNS 和 HTTPS Certificates，缺哪样，`tailscale serve` 会打印启用链接。电脑名会进公开证书日志，名字里有个人信息的话改个名。Serve 随 `run.py` 一起停，服务器此后只监听本机，旧的 `http://100.x.y.z:8000` 链接作废。设置里选“普通 http”（`.env` 里 `TAILSCALE_SERVE=0`），或没装 Tailscale，就是老式 http 链接，Windows 会弹防火墙许可，允许 Python 即可。

**朋友走 Serve 进来**：朋友装 Tailscale，你在管理控制台邀请他进你的 tailnet，免费个人版能容纳 6 个用户。也可以只共享你这台电脑，看电影够用；但两位朋友之间想通摄像头和语音，得让他们彼此也能连通。进来之后打开链接，填名字，点“加入”。

**朋友不装 Tailscale，走 Funnel**：设置里选“任何有链接的人（Funnel）”（`.env` 里 `TAILSCALE_FUNNEL=1`），`run.py` 改启 `tailscale funnel`。链接还是 `https://….ts.net`，但对整个互联网开放，朋友只开浏览器。第一次启动会打印一个链接，用来给这台电脑开通 Funnel，分享卡片上显示为“允许”按钮。这个模式下链接密钥是房间唯一的锁，只发给一起看的人。语音和摄像头靠 Cloudflare 免费 STUN 服务器穿家用路由器，严格的公司网络、移动网络上可能还是连不上。电影走 Tailscale 中继，中继带宽上限官方没公布；实测家里上传约 30 Mbps 时，经 Funnel 到观众约 7–8 Mbps，5–6 Mbps 以内的文件播得舒服。画质“自动”（默认）时，更重的文件在 Funnel 上压到 4.5 Mbps（见“上传带宽”）。每位 Funnel 朋友都从同一中继拉自己的一份，所以“自动”下还要分 6 Mbps 总预算（`FUNNEL_BUDGET_KBPS`）：两位朋友每人 3 Mbps，三位每人 2 Mbps，下限 1.5 Mbps。H.264 文件几份加起来超预算，就转码不直发。放映员在本机看，不占名额。码率按打开电影时房间里的人数定。播放中途又有人进来，不会自动重启流（那会让所有人停几秒）；放映员和副放映员会收到通知：“现在有 3 位朋友经 Funnel 观看：电影在 2.0 Mbps 时更合适。现在重新编码吗？”点按钮就在当前位置重启。每多一个新人数只问一次；有人离开不问，下次跳出已转码区间或换下一部电影，画质自己涨回来。媒体卡片会写清码率为什么低，比如“4.0 Mbps → 2.0 Mbps · 为 3 位朋友”。

## 用法

1. **打开电影**。自己的文件：点“浏览…”，在放映员电脑弹出的文件对话框里选；或把完整路径填进“这台电脑上的文件路径”，点“打开文件”。两个入口只在放映员电脑上出现，防的是别人摸到你的磁盘。设了电影文件夹（设置 → 电影文件夹，或 `.env` 里 `LIBRARY_DIRS`），文件夹里的视频列在“电影文件夹”下，带搜索框，点一下打开。种子：粘贴磁力链接，点“添加种子”，里面有多个视频就从列表选一个。不用等整包下完：只下选中的文件，开头和结尾（容器头和索引）优先，然后按播放顺序下，头几秒到了就开播。打开过程中，画面区用进度条显示走到哪一步，种子还显示节点数、速度、下到多少；等待中的按钮转圈。点“取消”能停掉卡住的打开（没人做种可能等节点等几分钟）；打开另一部会顶掉正在打开的这部；正在放的那部不受影响，照常播。**多条音轨**（配音、原声）：媒体卡片里有“声音”选项，切换对所有人生效，流从当前位置重新开始。**磁盘空间**：种子打开的电影下到本机，越堆越多；设置 → 存储能看到占了多少，“清理”删掉除正在放的之外的全部。种子播放时，放映员在媒体卡片下载条下还有“🗑 删除其他的（6 GB）”和“📂 打开文件夹”。**剧集**：当前这集来自整季种子、电影文件夹，或放映员电脑上某个文件夹时，媒体卡片会显示“下一集：S01E05 World On Fire”，最后一分钟画面上也弹卡片，有权打开的人能点。集数顺序从文件名认（`S01E05`、`1x05`、`Episode 5`、`E05`、动画的 `- 05`），认不出按名字排，样片跳过。下一集沿用上一集的声音语言，字幕按你的语言偏好照常选。**续播**：每部电影停在哪，服务器记着（`data/positions.json`，最近 200 部）。再打开就暂停在那个位置，所有人看到“已在 42:10 续播”和“从头播放”。看到最后两分钟的，不记。**进度条预览图**：鼠标悬停或手指拖动进度条，显示那一刻的小图和时间，跟视频网站一样。图在后台生成，电影打开几秒后开始（一集 50 分钟的剧这里约 5 秒，只在显卡上解关键帧）。本机文件立刻生成；种子等下完才生成；插件的网络流不生成，那等于把整部电影从别人服务器再读一遍。预览图存 `data/thumbs`，保留最近打开的 20 部，每部约 0.5 MB。
2. **浏览片源**。“浏览”卡片是 [Stremio 插件](https://github.com/Stremio/stremio-addon-sdk/blob/master/docs/protocol.md) 给的目录：海报、搜索、季和集，还有插件知道的片源。点“打开”，这个片源放给所有人看。内置两个不托管内容的插件：Cinemeta（目录和详情）、Public Domain Movies（公共领域电影）。放映员能在“插件”下用 `…/manifest.json` 地址加别的插件，只存在本机 `data/addons.json`。“从 Stremio 导入”把同一台电脑 Stremio 桌面应用里装好的插件加进来：读磁盘上的插件列表，Stremio 不用运行，有回应的才加，Stremio 账号不碰。从插件打开的电影，“添加字幕”下有“搜索插件”，列出插件提供的字幕，按电影 id 和文件哈希匹配。插件不给字幕起名，同语言多条按插件顺序编号，#1 通常匹配最好。添加字幕时，你还没有主字幕，或主字幕同语言，它自动成为主字幕；对不上想试下一条，点一下就行。已添加的能“设为主字幕”，删掉的能重新添加。“这部电影的字幕”列表里标着你的主字幕和第二字幕。长列表做了收纳：片源在自己的框里，带搜索框（每个词都要命中）、插件选择器、画质按钮（4K、1080p、720p、SD，从片源名字和描述里认），一次显示 15 个；插件字幕你的语言排前面，一次 8 个。往下滚动找片源时，电影缩到角落小框跟着（点它滚回去，✕ 隐藏到你再往上滚）。Chrome 和 Edge 里，全屏旁边的窗口按钮把电影放进独立小窗，置顶在所有应用和显示器之上，字幕、指针、涂画都在里面，也就是画中画。
3. **添加字幕**。“添加字幕”下按语言代码搜 OpenSubtitles，比如 `zh,en,ru`；或直接上传 `.srt/.ass/.vtt` 文件。GBK、Big5 这类旧编码自动修正，样本里的土耳其语 `cp1254`、俄语 `cp1251` 也一样。**没有你的语言，就用 AI 翻**。搜索下面的“用 AI 翻译”拿语言模型译房间里已有的字幕，优先译英文那条，服务商在设置 → 字幕自动翻译里选。AI 模型懂上下文：DeepSeek、Claude、Gemini、Kimi、OpenAI、OpenRouter，或 Ollama、LM Studio 在本机跑的模型（免费，文本不出这台电脑）；其他兼容 OpenAI 或 Anthropic 协议的放“自定义”。逐行翻译的服务不懂电影上下文，胜在多有免费额度：Microsoft Translator（Azure 免费版每月约 200 万字符，够 30–40 部电影）、DeepL（每月 50 万，质量很好）、Google Cloud Translation（每月 50 万，要绑计费账号）、LibreTranslate（开源，本机运行，不用账号）、MyMemory（不用账号每天 5000 字符，留邮箱每天 50000，适合短试）。哪些需要账号，列表里写了。Google 翻译的非官方免费接口故意不收，用它违反 Google 条款。“列出模型”向服务商问有哪些模型，“试一下”先译两行看看。发出去的只有带编号的文本行，没有时间戳；先发电影简介（人物关系、谁对谁用敬语），再分块发台词。一部电影一两分钟，进度所有人可见，译文进每个人的列表并存下来，同一部电影不用付两次钱。花费一部约两美分到一美元，看模型。默认只有放映员和副放映员能发起，钱是放映员付的。设计说明在 [docs/altyazi-ceviri-plani.md](docs/altyazi-ceviri-plani.md)（土耳其语）。**文件内嵌的字幕**（MKV 文本轨，比如动画的“Multi-Subs”版）自动进列表，标“在文件里”，与文件同步：本机文件立刻进，种子下完才进（字幕轨散布在整个文件里）。图形字幕（蓝光 PGS）转不成文本；插件网络流也不会为找字幕把文件再读一遍。
4. **选自己的字幕**。上传的字幕进所有人的列表，屏幕上显示哪条，各选各的。“主字幕”是底部大号白字；“第二字幕”可选，在主字幕上方一行小黄字，两种语言同看（你中文 + 英文，朋友俄文 + 英文）。字号、高度、时间偏移都只影响自己，偏移还按字幕分别记：给另一个版本做的俄文字幕可能早 2 秒，土耳其语那条晚 1 秒，你调好的偏移下次选同一条还在。**自动对齐**：“这部电影的字幕”列表里点“自动对齐”，把对不上版本的字幕贴合到一条与文件匹配的字幕上。文件自带字幕、按哈希匹配的字幕优先推荐，选别的也行。台词起止时间与语言无关，所以俄文字幕能对齐到土耳其语字幕上。对齐算三件事：整体平移、帧率差（25 → 23.976 这类）、某个版本剪掉一场戏造成的分段平移。一两秒算完，结果作为新字幕进所有人的列表（“Russian · OpenSubtitles #1 · 已对齐”），旧的那条保留。两条字幕长得完全不像，就不对齐。计算在 Python 里只对字幕文本做；对齐到电影声音是后面的事。谁能发起，和翻译一样。**手动找偏移**：字幕偏移旁的“对齐”在聊天位置打开台词列表（宽屏在电影旁边，手机在电影下面）。搜一句有辨识度的台词，比如带人名的；听到时点它，或先点“刚听到了”再选台词。点一句，整条字幕平移；再点一句相隔至少 10 分钟的，还能修正帧率差（25 → 23.976 这类），不然越往后漂得越远。整个过程电影不停，别人的字幕不受影响。语言偏好会记住，新电影里该语言的字幕自动选中。
5. **指针和戳一下**。每个人的指针是一个带眼睛的球，带名字和颜色，浮在画面上方，4 秒不动淡出。点画面，你的球闪一下、荡开一圈波纹，所有人听到一声短音，音高由你的颜色决定；右边的铃铛关声音。同一次点击也对所有人播放或暂停；双击进全屏，不暂停。有人暂停，画面顶部写明是谁。加入时选自己的颜色和动物（猫、熊、兔子、狐狸、熊猫、老鼠、狗，或普通圆球）：你的球、摄像头关着时的小窗，都长着它的耳朵和口鼻，你说话时眼睛弯成开心的弧线。颜色按钮之后能改这两样。
6. **涂画**。右边画笔（`d`）在画面上画，所有人实时看到，不管屏幕多大都落在电影同一位置。播放时笔画几秒后淡出，暂停时留着。画笔下面的橡皮（`e`）擦掉经过之处任何人的涂画；旁边的选项切换成整条线一起拿掉。颜色按钮改球和画笔的颜色，垃圾桶清掉所有人的涂画。
7. **语音**。时间旁的麦克风按钮（`Ctrl+D`）开关麦克风，默认关，红色表示关着。声音直达其他人，不经服务器。关麦克风是真释放，标签页红点消失，名字旁出现划掉的麦克风图标。谁说话，谁的名字和球就亮起自己的颜色，电影音量自动压低一会儿。按钮旁的箭头选麦克风、关掉压低效果。点顶部某人的名字，调你听他的音量。扬声器回声还没测好之前，戴耳机。朋友要用 HTTPS 链接进来（见“安装”），普通 http 页面浏览器不给麦克风。
8. **摄像头**。摄像头按钮（`Ctrl+E`）同理，关掉就熄灯。有人开摄像头，画面右上出现小窗，不缩小电影：开着的人是实时画面，其他人是彩色球，你自己的画面镜像排在底部。全屏里小窗也在；手机上沿顶部排一行。按钮旁箭头选摄像头、隐藏自己的小窗或全部小窗。点开着的摄像头，它在画面上方放大（再点、✕ 或 `Esc` 缩回）；拖动移位，拉右下角缩放，位置记住，全屏和下次都算。点没开摄像头的人，或右键任意小窗，调那个人的音量。小窗太多、画面太矮时，小窗自动变小，不会被切掉。拖到任意角落都行，角上的小按钮能让它们再小一号。一路摄像头对每位观众最多发约 0.5 Mbps。
9. **加入之前先试设备**。加入界面有同样的麦克风、摄像头按钮，带预览和电平表，跟 Meet 里一样；那里开着，进房间就开着。两个默认都关。
10. **设一位副放映员**。放映员点顶部朋友的名字，点“设为副放映员”。他从此能看“电影文件夹”列表、从中开电影给所有人，但不能输路径、不能碰磁盘其他文件、不能改插件。名字旁出现“副放映员”小标签，同一处点“取消副放映员”收回。这个身份记在朋友的浏览器里，断线重连、应用重启都还在，放映员手动取消才失效。默认任何有链接的人都能开种子、开插件片源、关电影；设置里选“只有你和副放映员”（`.env` 里 `MEDIA_CONTROL=trusted`），就只有放映员和副放映员能动。同一个框里有“移出房间”，对付别处还开着的页面、手机上没走完加入流程的条目（显示为“?”）。被移出的页面退回加入界面，不会自动重连，重新加入即可。
11. **共享屏幕**。摄像头旁的屏幕按钮共享窗口、浏览器标签页或整个屏幕，浏览器支持时带声音（Windows 上的 Chrome 和 Edge）。共享画面盖住所有人的电影，电影暂停到共享结束；指针和画笔在共享画面上照样能用。一次只能一个人共享。放映员和副放映员点完直接共享；其他人选好要共享什么之后要等批准，放映员或副放映员看到“……想共享他们的屏幕”，点“允许”或“拒绝”。批准前什么都不发，30 秒没人答复请求失效。已经有人在共享时批准新的，旧的结束。放映员点顶部名字能停掉任何人的共享。画面直达其他人，和摄像头一样不经 Funnel。屏幕按钮旁的箭头设共享画质：自动（每位观众最高 4 Mbps，链路或处理器跟不上就保流畅、画面变糊）、高（最高 10 Mbps，保清晰、掉帧）、低（最高 720p、1.5 Mbps）。同一菜单实时显示画面尺寸、帧率、码率，还有是链路还是处理器在拖后腿。带 DRM 的网站（Netflix 之类）共享出来是黑屏。
12. **聊天**。宽屏上聊天是电影右边一列，和电影等高；手机竖屏在电影下面的框里。✕ 关闭，控制条气泡按钮（`c`）叫回来。全屏、小窗、中间尺寸屏幕（平板、横屏手机）上，聊天改在画面左下打开，气泡或 `c` 唤出，`Esc` 关闭。回车发送。聊天关着时新消息在同一角落闪几秒，按钮数字计数；控制条隐藏时左下留小点；你在别的标签页，标签标题显示未读数。最近 100 条留给后来加入的人，只存在放映员电脑内存里，应用重启就没。每条最多 500 字，连发五条要等一小会儿。http、https 网址自动变链接，新标签页打开；长网址中间缩略，悬停看全，复制也是全的。
13. **手机上**。顶栏保持一行，名字横向滚动；通知在底部；播放时涂画工具随控制条一起隐藏。横屏电影占满高度。iPhone 网页不能真全屏，全屏按钮让电影填满窗口。播放中屏幕不熄、不锁（HTTPS 链接上）。锁屏、通知、耳机按钮显示电影名，能对整个房间播放、暂停、快进/快退 10 秒，和页面按钮一样。
14. **断线自己恢复**。页面自动重连房间，链路只是安静一会儿也算（25 秒没服务器答复就重连），回来落在电影当前位置。语音、摄像头连接断了（切 Wi-Fi、笔记本睡眠）也自己重建。
15. **快捷键**。空格播放/暂停，← → 跳 10 秒，`f` 全屏，`m` 电影静音，`d` 画笔，`e` 橡皮，`c` 聊天，`Ctrl+D` 麦克风，`Ctrl+E` 摄像头，`Esc` 关画笔、聊天或放大的摄像头。点画面播放或暂停。触摸屏点画面只显示控制条，暂停全屋要用按钮。小画面任意位置快速双击进全屏。全屏时双击左四分之一快退、右四分之一快进 10 秒，连点累加（20、30 秒）合并成一次跳转；双击中间退回小画面。

16. **房间门禁和放映员的权力**。链接不再是唯一的钥匙。设置 → 房间里选房型：**长期房**（默认）链接长期有效；**短期房**有效期 1 小时、6 小时、24 小时或本场有效，过期链接自动作废并换新，设置页能看到剩余时间、续期，或立即作废换新链接。**加入审批**默认开（Funnel 和 Serve 都一样）：观众持链接进来先填名字、在等候页等，放映员和副放映员收到通知点同意才发通行证进房；没批准之前，电影流、字幕、字体、聊天、连接全都拿不到。被拒绝的人一分钟内不能再申请。放映员本机和副放映员免审批。**空房自动解散**默认开：所有人离开 5 分钟后房间解散、链接作废、停转码，播放进度保留；有人回来就取消。**人数上限**默认 8，满了新人进等候，放映员可以超额放行。同一浏览器只保留一个会话，新标签页顶掉旧的；同一地址最多 3 个并发会话（能取到真实地址时）。有人进房，放映员页面有提示。点顶部名字，“移出房间”之外还能**踢出并封禁**：被封的浏览器持链接也进不了等候页，设置里能查看和解除封禁。控制条的锁按钮是**播放临时锁**：锁上之后只有放映员和副放映员能暂停、拖动、换片，观众的按钮变灰。控制条还有**全场静音**按钮，一键静音所有人或解除。点顶部名字还能对单个人**强制静音、强制关摄像头**，被强制的人自己解不开，要放映员解除；成员列表会标出被强制的状态。副放映员有审批权，没有踢人、封禁和改设置的权力。老用户升级后默认长期房加审批开，原链接不变，放映员本机永远免审批。

17. **新界面**。影院蓝主色、放映光束字标（标语「同一场电影」）、毛玻璃控制条分播放/社交/放映员三组，播放时静止自动淡出；进度条分已播、已缓冲、未缓冲三段，悬停有缩略图；成员头像堆叠带状态标记，待审批有角标；字幕可在控制条快捷菜单里选轨、开关特效、调字号；画笔默认收起。加入页只填名字，形象选择折叠；等候是独立状态页。分享卡复制链接是主按钮，带门禁摘要，二维码折叠。手机横屏有专属布局，竖屏舞台吸顶、聊天抽屉。

界面语言有简体中文、土耳其语、英语、俄语，默认简体中文，手动切换后会保存选择。

## 快速测试

一台电脑，两个浏览器窗口，就能验一遍：

1. 在项目文件夹生成测试视频，2 分钟长，画面是大号秒数，规格学种子文件，H.264 视频加 AC3 5.1 音频：
   ```powershell
   ffmpeg -f lavfi -i testsrc=size=1280x720:rate=24 -f lavfi -i "sine=frequency=440" -t 120 -c:v libx264 -g 48 -pix_fmt yuv420p -af volume=0.1 -c:a ac3 -ac 6 samples\test-video.mkv
   ```
2. `.\.venv\Scripts\python run.py` 启动，打开“本机打开”链接，填名字，点“加入”。
3. 点“浏览…”选 `samples\test-video.mkv`，或把完整路径粘进“这台电脑上的文件路径”。文件资源管理器里右键文件“复制为路径”就行，带引号没关系。
4. 无痕窗口打开同一链接，换个名字加入。
5. “添加字幕”下，第一个窗口上传 `samples\test.tr.srt` 语言填 `tr`，第二个上传 `samples\test.ru.srt` 填 `ru`。两个都是旧编码（cp1254、cp1251），土耳其语和俄语字母应该正常显示。
6. 点播放。字幕秒数对上画面大数字，两个窗口停在同一帧。再试跳转、暂停、±0.5 偏移。
7. 一个窗口里鼠标移到画面上，另一个窗口出现带你名字和颜色的球；点一下，球闪，两个窗口都响一声。按 `d` 画一笔，另一个窗口同一位置出现。

想试真实种子，用 Sintel，Blender 基金会 CC BY 开放许可的电影：

```
magnet:?xt=urn:btih:08ada5a7a6183aae1e09d831df6748d566095a10&dn=Sintel&tr=udp%3A%2F%2Fexplodie.org%3A6969&tr=udp%3A%2F%2Ftracker.coppersurfer.tk%3A6969&tr=udp%3A%2F%2Ftracker.empire-js.us%3A1337&tr=udp%3A%2F%2Ftracker.leechers-paradise.org%3A6969&tr=udp%3A%2F%2Ftracker.opentrackr.org%3A1337&tr=wss%3A%2F%2Ftracker.btorrent.xyz&tr=wss%3A%2F%2Ftracker.fastcast.nz&tr=wss%3A%2F%2Ftracker.openwebtorrent.com&ws=https%3A%2F%2Fwebtorrent.io%2Ftorrents%2F&xs=https%3A%2F%2Fwebtorrent.io%2Ftorrents%2Fsintel.torrent
```

## 上传带宽（每位观众）

上传需求 ≈ 文件码率 × 1.3。不知道码率就估：2 小时电影，文件大小（GB）× 1.1 ≈ Mbps。

| 片源 | 码率 | 上传多少舒服 |
|---|---|---|
| 紧凑的 1080p（2 小时电影，2-3 GB） | 2.5-3.5 Mbps | 5 Mbps |
| 1080p WEB-DL（4-7 GB） | 5-8 Mbps | 8-10 Mbps |
| 1080p BluRay 压制（8-12 GB） | 9-14 Mbps | 15+ Mbps，或转码 |
| 手机录制（1080p） | 约 15-20 Mbps | 转码 |
| 转码后的流（`TRANSCODE_KBPS=5000`） | 5 Mbps | 8 Mbps |

两位观众，需求翻倍。上传吃紧就在设置 → 画质选“手动限制”，比如 6 Mbps（`.env` 里 `MAX_COPY_KBPS=6000`），更重的文件自动转码。SDR 的 HEVC/x265（Main 或 Main 10，不超过 `MAX_HEIGHT`）只要房间里每个浏览器都能播，也直发不转码（`hvc1`）；进来一个不支持的浏览器，或某个浏览器解码失败，立刻切转码，直到他离开后的下一次跳转。HDR 的 HEVC 和 4K 文件一律转码。转码码率封顶在源视频码率两倍（下限 1.5 Mbps），不超过 `TRANSCODE_KBPS`：1.1 Mbps 的 x265 一集转成 2.2 Mbps，不会硬拉到 4.5。媒体卡片两个数字都显示，比如“1.2 Mbps → 2.2 Mbps”。转码能用显卡就用显卡（NVIDIA、Intel、AMD，启动时先试，试不过用 CPU），媒体卡片写明用的哪个。实测 NVENC 的 CPU 时间是 `libx264` 的三分之一，耗时一半。`VIDEO_ENCODER` 可以手动指定。

解码也尽量交给显卡：NVIDIA 卡用自家解码器，其他情况 Windows 用 D3D11、Mac 用 VideoToolbox，Linux 在 CPU 上解。4K HEVC 10-bit 最吃这一套，实测 20 秒片段的 CPU 时间从 30 秒降到 6.7 秒。HDR 电影（HDR10、HLG、杜比视界）转成 SDR 色彩，不然在普通屏幕和浏览器里灰蒙蒙发白：显卡上用 libplacebo（Vulkan，杜比视界也读得懂），没 Vulkan 显卡就在 CPU 上用 zscale（1080p 约占 2–3 个核心）。全程显卡时，4K 杜比视界以 4 倍实时速度转码，CPU 只占约五分之一个核心。启动时整套先试一遍；真片子上显卡翻车，那部电影自己回退 CPU。媒体卡片显示“HDR → SDR”。`HW_DECODE`、`HDR_TONEMAP` 能关掉或手动选。

## 设置（.env）

大多数设置在设置页面里调。`.env` 给开发者和页面没覆盖的项用，写在 `.env` 里的值压过页面。

| 变量 | 默认 | 说明 |
|---|---|---|
| `PORT` | 8000 | Web 服务器端口 |
| `TAILSCALE_SERVE` | 1 | Tailscale 在运行时走 Serve 的 HTTPS 链接，0 = 普通 http |
| `TAILSCALE_FUNNEL` | 0 | 1 = 走 Funnel 的 HTTPS 链接，对互联网开放，朋友不用装 Tailscale |
| `LIBRARY_DIRS` | – | 电影文件夹，`;` 分隔（比如 `D:\Films;E:\Series`），视频列在“电影文件夹”下，放映员和副放映员能看 |
| `JOIN_APPROVAL` | on | `off` = 不审批，持链接直接进（人数上限和封禁仍生效） |
| `AUTO_DISSOLVE` | on | `off` = 空房不自动解散 |
| `MEDIA_CONTROL` | everyone | `trusted` = 只有放映员和副放映员能打开、关闭电影 |
| `BUFFER_WAIT` | wait | `skip` = 打开可选的 **60 秒规则**（卡 20 秒房间先走，卡住的人 60 秒内不暂停房间） |
| `ADDONS_BUILTIN` | 1 | 0 = 不要内置插件（Cinemeta、Public Domain Movies），只用手动加的 |
| `ADDONS_STREMIO` | 0 | 1 = 启动时若还没手动加过插件，导入本机 Stremio 里装好的 |
| `AI_PROVIDER` | deepseek | 字幕翻译服务商：`deepseek`、`claude`、`gemini`、`kimi`、`openai`、`openrouter`、`ollama`、`lmstudio`、`custom`，或逐行翻译服务 `deepl`、`microsoft`、`google`、`libretranslate`、`mymemory` |
| `AI_API_KEY` | | 服务商密钥。本机 Ollama、LM Studio、LibreTranslate 不需要，MyMemory 可填邮箱。没密钥翻译不启用 |
| `AI_MODEL` | 服务商的 | 比如 `deepseek-flash`、`claude-opus-5-5`；Microsoft 填 Azure 资源所在区域 |
| `AI_BASE_URL`、`AI_PROTOCOL` | 服务商的 | `custom` 用：接口地址和协议（`openai`、`anthropic` 或某个翻译服务） |
| `AI_TRANSLATE` | trusted | `everyone` = 房间里任何人都能发起翻译 |
| `STREMIO_DATA_DIR` | – | Stremio 数据不在常见位置时指这里（它的 `Local Storage\leveldb` 文件夹或上一级） |
| `ICE_SERVERS` | – | 语音、摄像头用的 `stun:` 地址，逗号分隔。留空：经 Tailscale 只用观众自己的地址，走 Funnel 用 Cloudflare 的 STUN |
| `TORRENT_UPLOAD_LIMIT` | 64 | 种子上传上限 KB/s，0 = 不限 |
| `MAX_COPY_KBPS` | 0（Funnel 上 5500） | 直发文件（H.264 / SDR HEVC）码率超过这个值就转码，0 = 永远原样直发 |
| `TRANSCODE_KBPS` | 5000（Funnel 上 4500） | 转码目标码率；源更轻时按源视频码率两倍，下限 1500 |
| `FUNNEL_BUDGET_KBPS` | Funnel 上“自动”画质时 6000，否则 0 | 只对 Funnel：中继总预算，按朋友人数分份，下限 1500；0 = 不分 |
| `VIDEO_ENCODER` | auto | 转码编码器：`auto` 有显卡用显卡（`h264_nvenc`、`h264_qsv`、`h264_amf`），否则 `libx264` |
| `HW_DECODE` | auto | 转码时谁解码：`auto` 显卡能用就用（`cuda`、`d3d11va`、`videotoolbox`），`off` 用 CPU，也可填 ffmpeg `-hwaccel` 名字 |
| `HDR_TONEMAP` | auto | HDR 转 SDR：`auto` 能用 `libplacebo`（显卡）就用，否则 `zscale`（CPU）；`off` 不转、原样发 |
| `MAX_HEIGHT` | 1080 | 转码最大高度 |
| `AUDIO_FILTER` | dynaudnorm=f=500:g=15 | 拉平忽大忽小的音量；留空关掉 |
| `OPENSUBTITLES_API_KEY` | – | 在 [opensubtitles.com/consumers](https://www.opensubtitles.com/consumers) 申请 |
| `OPENSUBTITLES_USERNAME` / `_PASSWORD` | – | 免费账号每天约 20 次字幕下载 |

种子下载会自己让路：ffmpeg 备好的内容超前播放 10 分钟以上，下载就降速，不和发给朋友的流抢同一条连接。

## 已知限制

- 一个房间，一部电影。房间靠链接密钥保护。
- 纯杜比视界电影（profile 5，没有 HDR10 基础层）只有 libplacebo（Vulkan 显卡）能转对颜色，CPU 路径不转、原样发。碰上这种片源，优先选 HDR10 版本。
- iPhone 上全屏不显示字幕，Safari 只能让视频本身全屏。横屏非全屏看。
- Netflix 这类 DRM 平台不支持，配套浏览器扩展在路线图上。
- 种子下载留在 `data/torrents`，去设置 → 存储点“清理”，或种子下载条下“删除其他的”，才删。

## 法律说明

同映不提供、不托管、不分发任何内容。它是为你自己的文件、或你有权观看和分享的内容做的。支持种子只是支持这个协议；用种子下载有版权的内容，你的 IP 在 swarm 里可见，观看的同时也在上传。同映说 Stremio 插件协议，内置的插件都不托管内容（Cinemeta 给目录和详情，Public Domain Movies 给公共领域电影）。你自己加哪些插件，是你的选择，你的责任。怎么用它，用户自己负责。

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

每个浏览器测试自带服务器和测试视频，开 Chromium 窗口跑。`two_viewers.py` 验同步、各自的字幕、指针在不同屏幕尺寸下是否落在黑边画面的同一位置、戳一下的声音、锁屏按钮（Media Session）、保持屏幕常亮、画笔与清除、聊天与链接，还有手机布局（聊天在电影下面、矮画面上方一排涂画工具、没全屏时画面区填满窗口）。GitHub Actions 每次推送在 Windows 和 Linux 上跑 `pytest`。`voice_camera.py` 模拟朋友经 Tailscale Serve 加入，验语音、摄像头小窗、第三人从预览加入、连接自愈（Chromium 假摄像头加合成语音当麦克风）。`film_file.py` 打开带两条音轨、两条内嵌字幕的视频，验字幕进两个窗口的列表、平移副本对齐回去、切声音两边都到、设置的存储部分、放映员的种子按钮。`slow_link.py` 把一位观众限速到 5 Mbps 电影码率以下，数房间停了几次，验 60 秒规则下没被等的人一分钟内不再拖停房间，且画面不变黑。`next_episode.py` 从文件夹两集中打开第一集，经媒体卡片和结尾卡片在两个窗口跳到第二集，再重开第一集验续播位置。`hevc_copy.py` 在 Chrome/Edge 打开 x265 文件（都没装就跳过），验 HEVC 直发和跳转，再加入第三位不支持 HEVC 的 Chromium 观众，验实时切转码、他离开后跳转切回直发。`setup_wizard.py` 用假 Tailscale（先登录、后运行）走完安装向导，存字幕密钥，加入后跟一遍导览。

浏览器控制台里敲 `cowatchDebug()`，能看同步数值：电影时间、预期位置、漂移。

目录布局：`server/`（FastAPI：房间、同步、媒体、字幕、指针涂画、语音摄像头信令、插件），`torrent-helper/`（Node：磁力链接转 HTTP 流），`web/`（客户端，hls.js 和二维码生成器在 `web/vendor`）。

## 后续阶段

2. 字幕自动化：语言偏好回退链、对齐到电影声音（对齐到另一条字幕已完成）、两遍 LLM 翻译。
3. 只用链接加入（DataChannel + TURN），码率不合自动转码。
4. 语音摄像头已经有了，待真实设备验证：扬声器回声、手机、经 Tailscale 的两台电脑。
5. 双向种子同步，DRM 平台扩展。

## 许可证

[GNU AGPL v3.0](LICENSE) 说白了：可以用、可以改、可以分享；改过的版本通过网络给别人用，用的人就有权拿到源代码。所以加入房间的页面上放了源代码链接，观众随时能拿到正在运行的这个版本的源代码。

`web/vendor/hls.light.min.js`：[hls.js](https://github.com/video-dev/hls.js)，Apache-2.0（`web/vendor/hls.js.LICENSE`）。
`web/vendor/qrcode.js`：[qrcode-generator](https://github.com/kazuhikoarase/qrcode-generator)，MIT（`web/vendor/qrcode.js.LICENSE`）。
