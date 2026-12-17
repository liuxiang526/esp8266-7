# esp8266-7
智慧寝室温湿度监测系统

## ESP01 室内温湿度时钟

![128×160 竖屏效果，示例数据，按固件绘图代码放大三倍](docs/esp01-clock.png)

ESP001 使用原有 D2 和 TFT 接线。屏幕上方为 24 小时时钟和小号秒数，暖橙色温度、青色相对湿度每 2 秒采样一次。历史数据仍可在网页中查询。预览为示例读数，非实拍。

先更新电脑端网关并运行 python gateway/live.py，再为第一块板烧录 nodemcuv2 环境。保留本地 src/wifi_local.h，确保板子连接电脑热点。ESP001 连接后和每分钟向 WSL 网关校时。首次同步前显示横线，断线后沿用已同步的时间继续走时，断电重启需要重新校时。单板离线热点模式不能从电脑获取时间。

字形已预生成，编译无须 Node.js。需调整字形时可用安装了 sharp 的 Node.js 运行 node tools/digits.cjs。tools/preview.c 可用 GCC 编译，传入当天秒数及温湿度的十倍整数，输出 128×160 RGB888 原始像素。tools/test_clock.c 验证校时帧、跨天和毫秒计数回绕。

## V3.1 实测数据同步

本地实物网关检测到 WSL 用户目录 ~/.local/share/esp8266-7/upstream.json 后启动 HTTPS 同步。配置包含 url（指向 /api/upload）和独立的 token，文件权限应为 600。也可从 gateway 目录单独运行 python3 sync.py，同一数据库只启用一个上传进程。每批最多 32 条，收到确认才更新 sent.row。演示数据库不参与。换服务器时需要重新初始化对应的同步进度。

云端在原部署目录增加 sync.py，更新 server.py、index.html、publish.py。在服务用户的 ~/.local/share/esp8266-7/receiver.json 设置 codes（admin 和 viewer 两个不同的字符串）和 upload（独立随机密钥），只允许服务用户读取。为 dorm-web 和 dorm-mqtt 同时设置 DORM_RECEIVER=1，运行网页时保留 DORM_CLOUD=1 并去掉 --demo。限制 /api/login 的请求频率，保持 HTTPS。网页使用访问码换取会话令牌，修改访问码后重启网页服务以失效旧令牌。上传密钥和访问码均不提交到仓库。

实测与模拟数据分别保存在 live.sqlite3 和 demo.sqlite3。云端只向本机 Mosquitto 发布最新实测数据，主题为 dorm/live/ESP001/data 和 dorm/live/ESP002/data。网页历史图表保留原采样时间。没有新上报时，节点会显示离线。

## V3.0 云端双节点模拟

仅用于新的 Ubuntu 22.04 或 24.04 ECS。检查 cloud/install.sh 后在仓库根目录以 root 运行 bash cloud/install.sh。脚本安装依赖和 Mosquitto，创建非登录用户 dorm-esp，将应用安装到 /opt/dorm-esp.*，启用 dorm-web 和 dorm-mqtt 两个 systemd 服务。再次部署会产生新的版本目录，保留数据目录。不会自动更改云安全组或配置公网入口。

- 云端演示独立运行两台模拟传感器，不依赖本地电脑。数据目录是 /var/lib/dorm-esp/.local/share/esp8266-7/。demo.keys 包含管理员与访客访问码，勿截图或上传。重启服务时保留访问码。
- 网页仅监听 127.0.0.1:18091，数据接口强制登录。后续部署 HTTPS 反向代理时，将上游 Host 设置为 127.0.0.1:18091。不要在公网直接开放此端口或 MQTT 端口。
- 本机 Mosquitto 通过 dorm/demo/ESP001/data 和 dorm/demo/ESP002/data 发布最新模拟读数，QoS 1。通过 mosquitto_sub -h 127.0.0.1 -t 'dorm/demo/+/data' -v -C 2 验证。此版本不上传真实寝室数据。
- 启动检查用 systemctl status dorm-web dorm-mqtt mosquitto。停止演示可运行 systemctl disable --now dorm-web dorm-mqtt。释放云服务器之前，先下载所需的 CSV 或备份 SQLite 数据库。

## V2.4 设备自动发现

沿用下方的双节点模拟启动命令。刷新 8081 面板后，在“设备发现”中查看 UDP 响应和 TCP 在线状态。管理员可分别暂停、恢复两个模拟节点。暂停后 TCP 连接断开，距离最后一次 UDP 响应满 15 秒后设备变为未发现。恢复后等待下一次广播和页面刷新。访客仅可查看。

| 项目 | 两节点模拟 | 两块开发板 |
| --- | --- | --- |
| 广播源 | WSL 的 127.0.0.1 | Windows 热点 192.168.137.1 |
| 广播目标 | 127.255.255.255:18084 | 192.168.137.255:18084 |
| TCP 入口 | C 网关启动时动态分配 | 热点 18080 转发到 WSL 18081 |
| 设备地址 | 回环测试地址 127.0.0.11 和 127.0.0.12 | 从 UDP 响应的源地址获取 |

每 5 秒发一轮 ASCII 广播，每轮最多等 2 秒。查询格式为 ESP7?、16 位小写十六进制随机串、TCP 端口，字段以单个空格分隔，无换行。节点单播回应 ESP7!、原随机串和十进制节点编号（1 或 2）。网关核对随机串、来源网段和节点编号，同一轮按节点去重。随机串用于区分轮次，不提供身份验证。页面中的毫秒数是广播到收到响应的间隔。

模拟节点收到首次查询才连接 TCP，模拟广播仅限本机回环。实物模式由 gateway/live.py 在热点网卡广播，避免依赖跨 WSL NAT 传递广播。Windows 与 WSL 在本地通过被 Git 忽略的 .hotspot-discovery.json 共享最近响应。两块传感器板需要分别烧录 nodemcuv2 和 esp002 的新固件才能回应 UDP。旧固件仍可上报 TCP 数据。新固件在未收到广播时约 5.5 秒后回退到原 TCP 连接方式。

在工程根目录运行 wsl -d Ubuntu-24.04 -- make -C gateway test，可验证广播、掉线重连、非法响应过滤及原有网关功能。

## V2.3 双节点模拟与报警

不接开发板也能演示。在 Windows 工程根目录运行以下命令，保持窗口开启。Ubuntu 24.04 需要 gcc、make、libsqlite3-dev、python3。

~~~cmd
wsl -d Ubuntu-24.04 -- make -C gateway dashboard
~~~

打开 [电脑模拟面板](http://127.0.0.1:8081/)。ESP001、ESP002 每 5 秒经本机 TCP 发一组模拟读数，演示使用独立的 demo.sqlite3 和随机 TCP 端口。标题和 CSV 标有模拟来源。原来的 make demo 仍是独立的三节点命令行测试。输入 quit 可结束当前网关。

### 登录与手机查看

本机默认可只读查看，手机必须登录。每次启动都会生成新的访客码和管理员码。在第二个 CMD 窗口运行以下命令查看本次访问码。访客只读，管理员可以在“设备与阈值”修改名称与两台设备共用的上下限。请勿将访问码发到公共仓库。

~~~cmd
wsl -d Ubuntu-24.04 -- sh -c "cat ~/.local/share/esp8266-7/demo.keys"
~~~

手机访问为可选功能。开启 Windows 移动热点后，在工程根目录另开终端运行以下命令。

~~~cmd
python gateway\mobile.py demo
~~~

手机连接此热点后打开 http://192.168.137.1:18083/ 。此入口通过 Windows 转发到 WSL 本机的 8091 端口，使用 HTTP，仅适用于可信热点。Windows 入站规则应仅允许热点接口、该 Python 程序和热点子网访问 TCP 18083。关闭转发窗口即可停止手机入口。要切换到实物服务，请先停止该转发、启动下方实物网关，再将 mobile.py 参数改为 live（内部端口 8090），访问码文件改为 live.keys。

### 报警和趋势

- 服务端每秒检查状态，越限、离线和传感器故障会记录触发时间，恢复后写入结束时间。无需一直开着网页。提醒限网页内显示，没有短信、系统推送或硬件蜂鸣器。
- 默认温度 16–28 °C、湿度 30–65%，均为演示设置。“舒适”仅表示两项在配置范围内。模拟阳台会周期性超过湿度上限，可用来演示报警和恢复。
- 设备卡片展示北京时间当天的采样均值。趋势区显示当前温差和湿度差。设置、读数和报警分别保存在各自模式的数据库。

## 双节点历史监测

运行下方实物网关后，在这台电脑打开 [监测面板](http://127.0.0.1:8080/)。网页只监听本机，每 5 秒刷新一次。ESP001 和 ESP002 默认分别标为寝室和阳台。设备断线、超过 15 秒没有新数据或传感器故障时，页面不再把旧读数显示为当前值。

- 选择最近 10 分钟、1 小时、24 小时或 7 天查看趋势。记录不足时横轴按可用数据展开。长时段曲线按时间段取平均值，CSV 和最高、最低值使用原始记录。
- 查询接口为 GET /api/devices?range=10m，下载接口为 GET /history.csv?range=10m。range 支持 10m、1h、24h 和 7d。
- SQLite 文件保存在 Ubuntu 当前用户的 ~/.local/share/esp8266-7/live.sqlite3。模拟和测试不写入此文件。历史从首次运行新版服务开始累积，关闭服务期间不采集。数据不会自动清理。
- 网关使用 C 和 SQLite，网页服务使用 Python 标准库。Ubuntu 下先安装依赖，执行 sudo apt install gcc make libsqlite3-dev python3。

## 实物联网（Windows 移动热点 + WSL2）

1. 打开 Windows 2.4 GHz 移动热点。此版本使用热点地址 192.168.137.1/24 和 WSL2 NAT 模式。Windows 需要 Python 3，Ubuntu-24.04 需要 make 和 gcc。只在可信的热点子网使用，协议没有加密或设备身份验证。
2. 按下方说明配置 src/secrets.h，再复制 src/wifi_local.h.example 为 src/wifi_local.h，填写电脑热点的名称和密码。前者用于开发板自己的热点，后者用于连接电脑。不要提交这两个本地文件或包含密码的固件。没有 wifi_local.h 时，默认固件仍支持单板模式。
3. 在工程根目录运行以下命令启动实物网关。保持窗口开启，只运行一份。不要用 make demo 查看实物数据。

~~~cmd
python gateway\live.py
~~~

4. 一次只接一块待烧录的板。通过 PlatformIO 选择对应环境上传。ESP001 和 ESP002 的 DHT11 数据线均接 D2，电源接 3V3，地线接 GND。

| 环境 | 设备 | 用途 |
| --- | --- | --- |
| nodemcuv2（默认） | ESP001 | 寝室 DHT11、TFT、原有热点网页 |
| esp002 | ESP002 | 第二个 DHT11 |
| esp003 | ESP003 | 板载 LED，低电平点亮 |

节点从 DHCP 获得电脑热点地址，每 5 秒发送心跳。采集节点约每 2 秒采样一次，正常时约每 6 秒上报一次。串口波特率为 115200。网关收到 ONLINE 后可用 list 查看状态，ESP003 在线后可用 on 和 off 控制，quit 退出。收到 SENSOR_ERROR 表示采集失败，先检查 D2 和供电。ESP001 自带网页可通过热点分配给它的 IP 访问，地址以串口 STA 输出为准。

Windows 进程只监听热点地址的 TCP 18080，转发到 WSL eth0 的 TCP 18081。若串口反复显示 STA 且没有 ONLINE，检查热点入站权限。仅允许热点网卡、热点子网和运行 live.py 的 Python 程序访问 TCP 18080。模拟网关使用单独的本机端口 8000。

## V2.0 三节点网关演示

在 Windows 的 CMD 或 PowerShell 中运行以下命令。请先将终端切换到本工程根目录，使用已安装 GCC、Make 和 Python 3.11 以上版本的 Ubuntu 24.04。

~~~cmd
wsl -d Ubuntu-24.04 -- make -C gateway demo
~~~

看到两条温湿度读数和一条 LED 状态后，输入 list 查看三台模拟设备，on 和 off 控制模拟灯，quit 退出。演示只在本机运行，不需要接开发板。参见[网关协议与测试](gateway/README.md)。

## 单板固件使用方法

项目使用 NodeMCU ESP8266 和 DHT11，每 2 秒采样一次，同时更新串口、TFT 和本地网页。

1. 用 PlatformIO 打开工程，把 src/secrets.h.example 复制为 src/secrets.h，设置自己的热点密码（8 至 63 个 ASCII 字符）。本地密码文件不参与版本控制。
2. 断电接线。DHT11 数据线接 D2。TFT 使用 ST7735 128×160 黑标配置（INITR_BLACKTAB，RGB，零偏移），SCK 接 D5，SDA 接 D7，RES 接 D0，RS 接 D1，CS 接 D8。按模块规格连接电源和背光。
3. 运行 `pio run -t upload -t monitor` 烧录并打开 115200 波特率串口监视器。
4. 手机连接 DHT11-8266 热点，保持连接并访问 http://192.168.4.1/ 。网页在浏览器中保留最近两分钟的趋势数据。

## 接线图

先断开 USB 电源。TFT 背面朝向自己、排针朝上时，最右侧为 1 号 GND。

![ESP8266、DHT11 和 1.77 英寸 TFT 接线图](docs/wiring.png)

[高清图片](docs/wiring.png) · [矢量图](docs/wiring.svg)
