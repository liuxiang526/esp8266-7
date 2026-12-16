# esp8266-7
智慧寝室温湿度监测系统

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
