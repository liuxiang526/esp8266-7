# esp8266-7
智慧寝室温湿度监测系统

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
2. 断电接线。DHT11 数据线接 D2。TFT 使用 ST7735 128×160 绿标配置，SCK 接 D5，SDA 接 D7，RES 接 D0，RS 接 D1，CS 接 D8。按模块规格连接电源和背光。
3. 运行 `pio run -t upload -t monitor` 烧录并打开 115200 波特率串口监视器。
4. 手机连接 DHT11-8266 热点，保持连接并访问 http://192.168.4.1/ 。网页在浏览器中保留最近两分钟的趋势数据。

## 接线图

先断开 USB 电源。TFT 背面朝向自己、排针朝上时，最右侧为 1 号 GND。

![ESP8266、DHT11 和 1.77 英寸 TFT 接线图](docs/wiring.png)

[高清图片](docs/wiring.png) · [矢量图](docs/wiring.svg)
