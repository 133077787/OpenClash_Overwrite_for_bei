# OpenClash_Overwrite_for_bei

> 一份自用的 OpenClash 覆写模块。旁路由场景，节点选择以 **Url-test** 或 **Smart** 为主，
> 规则按服务拆到能单独切的粒度——不是"国内直连 / 国外代理"两刀切。

节点永远来自你自己的订阅，本仓库只接管三件事：**DNS**、**策略组**、**规则**。

---

## 为什么不用现成的

参考原型 [Giveupmoon/OpenClash_Overwrite](https://github.com/Giveupmoon/OpenClash_Overwrite) 的思路是
「下载一份完整 YAML → 用 `CONFIG_FILE` 指过去」，胜在干净，但落到日常使用有几个坎：

| 原型做法 | 问题 | 本仓库的做法 |
|---|---|---|
| `DOWNLOAD_FILE` 拉整份 YAML 再 `CONFIG_FILE` 切换 | 多一个外部文件依赖，下载失败就没有配置可用 | 单文件自包含，`[YAML]` 段直接 `rules!` / `proxy-groups!` 全量替换 |
| 分组 `filter` 用 `^(?=.*(?i)(港\|HK)).*$` | 前瞻断言在 Go RE2 里不被支持，能不能用取决于内核实现 | 一律 `(?i)(...)` + `exclude-filter`，不写 `(?=...)` / `(?!...)` |
| 即时通讯、社交媒体共用一个"香港节点" | Telegram 和 X 抢同一个出口，一个不合适就得全改 | 每个服务一个 select 组，默认值分开，可单独切 |
| 没有广告拦截 | 国内 App 的开屏、追踪照旧 | REIJI007 域名表 + `category-ads-all` 双份，指向可一键放行的组 |
| 规则里混用 `GEOSITE` / `GEOIP` | 依赖 geosite.dat / mmdb，Geo 数据没下全就启动失败 | 全部走 `rule-providers`（mrs），**整条规则链不依赖 Geo 数据库** |

分流分层参考了 [Aethersailor/Custom_OpenClash_Rules](https://github.com/Aethersailor/Custom_OpenClash_Rules)
的直连/代理纠正思路、[Lanlan13-14/Rules](https://github.com/Lanlan13-14/Rules) 的 PCDN 与游戏规则拆分、
以及 [REIJI007/AdBlock_Rule_For_Clash](https://github.com/REIJI007/AdBlock_Rule_For_Clash) 的广告表。

---

## 前置条件

- OpenClash **dev 分支**（`format: mrs` 的规则集需要较新的内核；参考项目标注的最低版本是 v0.47.006）
- 路由器能访问 `raw.githubusercontent.com`（实测 200/0.5s）；不能的话见下面「镜像」
- 已配好订阅，且订阅里有可用节点（本模块不碰 `proxies` / `proxy-providers`）
- 旁路由场景：客户端网关已指向旁路由

> 不装 Geo 数据库也能跑：本模块的规则全部是 rule-providers，没有 `GEOSITE` / `GEOIP` 规则。

---

## 目录结构

```
.
├── src/                        源码片段，唯一需要维护的地方
│   ├── 00-general.conf         [General] 段：UCI 层基线（运行模式 / DNS / 旁路由 / Smart）
│   ├── 10-dns.yaml             dns：DoH、Fake-IP、fake-ip-filter
│   ├── 20-providers.yaml       rule-providers!：48 个规则集
│   ├── 30-groups.yaml          proxy-groups!：37 个策略组
│   ├── full/                   仅完整配置形态使用
│   │   └── proxy-providers.yaml  自建 proxy-providers（订阅 URL 由 EN_KEY 注入）
│   └── rules/                  规则片段，构建时拼进同一个 rules!
│       ├── 10-bootstrap.yaml   内网 / 私有地址
│       ├── 15-cloudflare.yaml  Cloudflare 人机验证（最早，防止被抢）
│       ├── 20-adblock.yaml     广告拦截（ADBLOCK=0 时整段剔除）
│       ├── 30-direct.yaml      直连纠正 / PT·PCDN / Steam·游戏 CDN
│       ├── 40-ai.yaml          ChatGPT / Claude / Gemini / 长尾 AI
│       ├── 50-media.yaml       流媒体 / 音乐 / 二次元 / Bilibili
│       ├── 60-social.yaml      通讯 / 社媒 / Discord
│       ├── 65-nsfw.yaml        NSFW / 敏感内容（category-porn）
│       ├── 68-google-fcm.yaml  谷歌 FCM 推送（排在 70 之前，避免被 google 分类吃掉）
│       ├── 70-platform.yaml    GitHub / 微软 / 苹果 / 谷歌 / 支付 / 游戏
│       └── 80-final.yaml       自定义代理 → gfw → 大陆兜底 → MATCH
├── profiles/                   变体差异，只覆盖 [General] 里的少数几项
│   ├── url-test.env            旁路由 · Url-test · IPv4
│   ├── smart.env               旁路由 · Smart · IPv4
│   └── ipv6.env                旁路由 · Url-test · 双栈
├── scripts/
│   ├── build.sh                片段拼装 → dist/*.conf（ADBLOCK=0 可去掉广告拦截）
│   └── check.py                静态校验，见「校验」
├── dist/                       产物；OpenClash 里填的订阅地址指向这里
│   └── yaml/                   完整配置形态的 YAML（由 _full.conf 的 CONFIG_FILE 指向）
├── subconverter/               OpenClash 在线订阅转换模板（改自 Aethersailor/Custom_Clash.ini）
│   ├── Custom_Clash.ini        只换规则/分组两段，其余保留原模板
│   └── rules/*.yaml            原 rules 里写死的单条规则（clash-classic payload），托管在本仓库
└── .github/workflows/build.yml CI：改 src 后自动构建 + 校验 + 回写 dist
```

**为什么拆片段**：`[YAML]` 段里同一个顶层键只能出现一次（重复键后者覆盖前者），
所以规则不能拆成多个 `rules!:`。构建脚本把 `src/rules/*.yaml` 按文件名顺序拼进一个
`rules!:`，每个片段内部只写裸的 `- RULE,...` 行——改分流时只动一个文件，不用碰其它部分。

---

## 快速开始

1. **添加模块**：服务 → OpenClash → 运行状态 → 顶部 **Overwrite Module** 按钮 →
   左下「+ 添加新模块」→ 选「订阅链接」，填下面的 URL → 下一步。
   `#!NAME` / `#!DESC` / `#!CONFIG` 会自动回填，配置匹配保持 `all` 即可。
2. **打开开关**：新建模块默认 `enable=0`，在模块列表里把开关打开。
3. **重启插件**：`/etc/init.d/openclash restart`。
   ⚠️ `reload` 只重载防火墙，**不会重跑覆写**，改了模块内容也必须 restart。

### 变体与地址

| 变体 | 用途 | 文件 |
|---|---|---|
| Url-test | 旁路由默认选择，IPv4 | [`dist/OpenClash_Overwrite_for_bei.conf`](https://raw.githubusercontent.com/133077787/OpenClash_Overwrite_for_bei/main/dist/OpenClash_Overwrite_for_bei.conf) |
| Smart | 旁路由 + Smart 内核 | [`dist/OpenClash_Overwrite_for_bei_smart.conf`](https://raw.githubusercontent.com/133077787/OpenClash_Overwrite_for_bei/main/dist/OpenClash_Overwrite_for_bei_smart.conf) |
| 双栈 | 需要 IPv6 代理 | [`dist/OpenClash_Overwrite_for_bei_ipv6.conf`](https://raw.githubusercontent.com/133077787/OpenClash_Overwrite_for_bei/main/dist/OpenClash_Overwrite_for_bei_ipv6.conf) |
| 完整配置 | 自控 proxy-providers（见下节） | [`dist/OpenClash_Overwrite_for_bei_full.conf`](https://raw.githubusercontent.com/133077787/OpenClash_Overwrite_for_bei/main/dist/OpenClash_Overwrite_for_bei_full.conf) |

**镜像与 `GITHUB_ADDRESS_MOD`**

那个开关对本项目**无效**。它替换的是插件生成配置里的 provider URL，而我们的
`rule-providers!` 在它之后整体覆盖（`[YAML]` 在 `yml_rules_change.sh` 之后执行）。

规则集地址由构建期决定，**默认直连 `raw.githubusercontent.com`**：

```sh
bash scripts/build.sh                                    # 默认直连
PROVIDER_PREFIX=https://v4.gh-proxy.org/ bash scripts/build.sh   # 走镜像
```

它同时作用于 49 个 rule-provider 和完整形态的 `DOWNLOAD_FILE`。

> **不要默认用 gh-proxy。** 实测 `v4.gh-proxy.org` 解析到 Cloudflare（`104.16.x`），
> 而部分机场节点连 Cloudflare 整段被 RST —— 表现是 `curl` 直接 `000` 超时，
> `DOWNLOAD_FILE` 会挂满 4 分半然后判定模块失败、回退到订阅配置，插件起不来。
>` 直连 raw 走 Fastly（`185.199.x`），不受这个影响。

**Smart 变体的前提**：Smart 是 [vernesong/mihomo](https://github.com/vernesong/mihomo) 的分支特性，
上游 mihomo 没有。用之前确认「插件设置 → 版本更新」里已经切到 Smart 内核；
内核没装就在模块里写 `CORE_TYPE = Smart` + `AUTO_SMART_SWITCH = 1`，`type: smart` 会解析失败。
不想折腾就用 Url-test 变体。

---

## 两种形态

同一套 `src/` 片段渲染出两种交付方式，规则、策略组、DNS 完全相同，只是"谁拥有配置文件"不同。

| | 覆写形态 `dist/*.conf` | 完整配置形态 `dist/*_full.conf` + `dist/yaml/*.yaml` |
|---|---|---|
| 原理 | `[YAML]` 段全量替换插件生成配置里的 dns / 规则 / 策略组 | 薄壳模块用 `DOWNLOAD_FILE` 拉一份完整 YAML，`CONFIG_FILE` 切过去 |
| 节点来源 | 插件合并的多订阅（`include-all` 吸收） | 自建 `proxy-providers`，指向你自己的订阅 |
| 部署 | 填 URL，`config=all`，启用 | 填 URL + `EN_KEY` 参数，启用 |
| 适合 | 多订阅混用、想少维护 | 想自控节点过滤 / 健康检查 / provider 参数 |
| 失败模式 | 覆盖不到的部分走兜底规则 | `DOWNLOAD_FILE` 失败就没有配置可用 |

### 部署完整配置形态

1. **先停用覆写形态的模块**。两个都是 `config=all`，同时启用会互相覆盖（后执行的会把 `CONFIG_FILE` 改走）。
2. 新增模块，订阅链接填：

   ```
   https://raw.githubusercontent.com/133077787/OpenClash_Overwrite_for_bei/main/dist/OpenClash_Overwrite_for_bei_full.conf
   ```

3. 模块参数里把 **`EN_KEY`** 填成你的机场订阅链接（`#!ENV` 只会预填键名，值要自己填）。它由 `[Overwrite]` 的 `ruby_map_edit` 写进 `proxy-providers.sub.url`。
4. 启用 → **刷新** → `/etc/init.d/openclash restart`。
5. 验证切换生效：

   ```sh
   uci get openclash.config.config_path
   # 期望: /etc/openclash/config/OCB_for_bei_full.yaml
   ```

### 没有定时任务，配置在插件启动时更新

`DOWNLOAD_FILE` 写的是 `cron=0, force=true`：

- `cron=0`：不注册计划任务，不会出现 `#openclash-overwrite-download` 那类 crontab 条目
- `force=true`：**每次插件启动都重新拉一遍**，规则改动重启后即生效
- 代价：在路由器上手工改这份 YAML 会被重启覆盖——要长期改就改仓库里的 `src/`

更新流程就一步：**刷新模块 → 重启**（改了 `src/` 记得先 build 并推上去）。

节点订阅不用手动管，`proxy-providers.interval: 86400` 每 24 小时自己更新一次；
想立刻拉一遍就重启插件。

> 早先的版本把 `cron=0 6 * * *` 写进了 `DOWNLOAD_FILE`，OpenClash 因此在计划任务里注册了
> `0 6 * * * ... #openclash-overwrite-download`。该字段已去掉；重启后如果那条还在，
> 到「系统 → 计划任务」手动删掉带 `#openclash-overwrite-download` 的那一行。

> 完整形态依赖 `DOWNLOAD_FILE` 成功。第一次启用时如果下载失败，插件会没有可用配置——先确认路由器能访问 GitHub，或把 `profiles/full.env` 里的 `RAW_BASE` 换成镜像再重新构建。
> 另外别在路由器上直接改模块文件，点「刷新」会被覆盖回仓库里的版本。


## 订阅转换模板（OpenClash 在线订阅转换）

基于 [Aethersailor/Custom_OpenClash_Rules](https://github.com/Aethersailor/Custom_OpenClash_Rules) 的
[`cfg/Custom_Clash.ini`](https://github.com/Aethersailor/Custom_OpenClash_Rules/blob/main/cfg/Custom_Clash.ini)
修改：**只替换了「规则」与「分组」两段**，文件头注释、`[custom]` 结构、`enable_rule_generator=true`、
`overwrite_original_rules=true` 等其余配置原样保留。

文件：[`subconverter/Custom_Clash.ini`](subconverter/Custom_Clash.ini)

**用法**（OpenClash 的订阅转换，不是 sub-web 的 `[proxy_groups]` 语法）：

1. 订阅管理 → 编辑订阅 → 启用「在线订阅转换」
2. 模板选「自定义/远程」，填地址：

   ```text
   https://raw.githubusercontent.com/133077787/OpenClash_Overwrite_for_bei/main/subconverter/Custom_Clash.ini
   ```

3. 保存并更新订阅。

与 `src/` 的对应关系：

| 原模板写法 | 本模板里的意思 | 对应本仓库 |
|---|---|---|
| `ruleset=组,[]GEOSITE,<category>` | Meta geosite 的 34 个域名规则集（**客户端本地 geosite 解析**，与原版一致） | `src/20-providers.yaml` 里指向 `MetaCubeX/meta-rules-dat/.../geo/geosite/*.mrs` 的 provider，category 即文件名去掉 `.mrs` |
| `ruleset=组,clash-domain:<url>.mrs,86400` | 4 个没有 geosite 等价物的规则集：REIJI007 广告表 + Aethersailor 的 3 个自定义规则集 | 保持原版的 `clash-domain` 写法 |
| `ruleset=组,[]GEOIP,<name>,no-resolve` | 标准 GeoIP 的 7 个 ipcidr 规则集 | `private_ip / cn_ip / netflix_ip / telegram_ip / twitter_ip / facebook_ip / google_ip` |
| `ruleset=组,clash-classic:<Aethersailor>.yaml,28800` | 自定义 IP 规则 | `steam_cdn_ip / custom_direct_ip / custom_proxy_ip` |
| `ruleset=组,clash-classic:<本仓库>/rules/*.yaml,86400` | 原 rules 里写死的单条域名规则 | `challenges.cloudflare.com`、FCM、DMM/Abema、Bilibili、Discord、ChatGPT… 按原位置插回 |
| `ruleset=🐟 漏网之鱼,[]FINAL` | 兜底 | `MATCH` |
| `custom_proxy_group=...` | 37 个策略组 | 与 `src/30-groups.yaml` 同名、同顺序；**默认出口按原版风格：服务组第一项是 `[]⚡ 自动选择`**，地区组留作手动选项（见下） |

**默认出口（`src/30-groups.yaml` 与 ini 已统一为同一套）**：

| 组 | 第一项（默认） |
|---|---|
| ChatGPT / Claude / Gemini / AI 其他 / YouTube / Spotify / TikTok / 国外媒体 / 即时通讯 / Telegram / X / Meta / Discord / NSFW / GitHub / 谷歌服务 / 支付金融 / 海外购物 | `[]⚡ 自动选择` |
| ⛩ 日区二次元 | `[]🗼 日本节点`（DMM / Abema / Niconico 锁日区，保留） |
| 🕹 游戏平台 | `[]DIRECT`（原版同为直连） |
| ☁ 微软服务 / 🍏 苹果服务 / 🎐 Bilibili / 📥 下载直连 / 🎯 全球直连 | `[]DIRECT` |
| 📲 谷歌 FCM / 🐟 漏网之鱼 | `[]🚀 节点选择`（其第一项就是自动选择） |
| 🛑 广告拦截 | `[]REJECT` |

早先两边都把 X/Meta/YouTube/TikTok 钉到日本、ChatGPT 钉美国、谷歌/Spotify/GitHub 钉香港，已统一改掉。
地区 url-test 只按单次延迟选节点，会选到 `日本•移联01`、`日本高速01`、`香港高速03`、`美国•移联01`
这类"测速正常、实际对部分目标间歇丢包"的节点——这正是"节点测速正常但打开软件没网"的来源；
原版全部回落到自动选择（全节点 url-test，当天选到稳定节点），所以显不出来。

**url-test 测速地址已改为 `https://www.gstatic.com/generate_204`**（原版同款）。
之前用的 `http://` 明文能被代理缓存/劫持，测速结果会虚低，mihomo 自己也会告警。
`interval: 120`、`tolerance: 50` 保持。

配套的 `subconverter/rules/*.yaml` 是 `clash-classic` 格式（`payload:` 列表），由 `src/rules` 里那些
写死的规则生成（`alt1-8-mtalk` 已展开成 8 条 `DOMAIN-SUFFIX`，`DST-PORT` 也在 FCM 那份 yaml 里）。
放成规则集是为了保持顺序——原模板只支持 `ruleset=`，没有在中间插单条规则的语法。

⚠️ `url-test` 组的地区过滤仍用 `(?i)` 前瞻正则（原模板同样写法），后端支持；别搬到 mihomo。

---

## 策略组

37 个组，分四层。区域组和自动/手动组用 `include-all` 吸收订阅里的全部节点（含 `proxy-providers`），
所以**换机场不用改模块**。

每个 `select` 组都铺满同一套菜单，在面板里可以直接换去向：
`⚡ 自动选择` / `✋ 手动选择` / `🏙 香港` / `🏝 台湾` / `🗼 日本` / `🦁 新加坡` / `🗽 美国` / `🌏 其他地区` / `DIRECT` / `REJECT`。
**表里「默认」列的第一项就是默认去向**，`REJECT` 一律排最后（误选等于把该服务打死）。
唯一例外是 `🛑 广告拦截`：只给 `REJECT` / `DIRECT`，避免误选地区把广告全放行。

| 组 | 类型 | 默认 | 什么时候手动切 |
|---|---|---|---|
| 🚀 节点选择 | select | 自动选择 → 手动 → 各地区 | 想一把梭指定地区时 |
| ⚡ 自动选择 | url-test | 全部节点，已排除"剩余流量/到期"类信息节点 | — |
| ✋ 手动选择 | select | 全部节点，手动挑 | 需要固定某个节点时 |
| 🏙 🏝 🗼 🦁 🗽 香港/台湾/日本/新加坡/美国 | url-test | 按节点名正则自动归组 | — |
| 🌏 其他地区 | url-test | 排除上面五个地区后的剩余节点 | — |
| 🤖 ChatGPT | select | **⚡ 自动选择** → 美国 → 日本 → 新加坡 → 台湾 → 香港 | 账号被风控时换地区 |
| 🧠 Claude | select | **⚡ 自动选择** → 美国 → 日本 → 新加坡 → 香港 | 同上 |
| ✨ Gemini | select | **⚡ 自动选择** → 美国 → 日本 → 新加坡 → 台湾 → 香港 | 同上 |
| 🛠 AI 其他 | select | **⚡ 自动选择** → 美国 → 新加坡 → 日本 | Perplexity / Copilot 等长尾 |
| 📺 YouTube | select | **⚡ 自动选择** → 日本 → 新加坡 → 香港 | 会员地区不符时切 |
| 🎵 Spotify | select | **⚡ 自动选择** → 香港 → 新加坡 → 日本 | 注册地区决定 |
| 📱 TikTok | select | **⚡ 自动选择** → 日本 → 美国 → 新加坡 | 必须原生 IP，不行就换 |
| 🎐 Bilibili | select | **DIRECT** → 台湾 → 香港 | 看港澳台番剧时切台湾/香港 |
| ⛩ 日区二次元 | select | 日本 | DMM / Abema / Niconico |
| 🎞 国外媒体 | select | **⚡ 自动选择** → 新加坡 → 香港 → 美国 → 台湾 | Netflix / Disney+ / HBO Max / Prime Video / Apple TV+ 及 `category-entertainment` 长尾，五家合并一组 |
| 📨 即时通讯 | select | **⚡ 自动选择** → 香港 → 新加坡 → 美国 | WhatsApp / Line / Signal |
| 💬 Telegram | select | **⚡ 自动选择** → 香港 → 新加坡 → 日本 | — |
| 🐦 X | select | **⚡ 自动选择** → 日本 → 香港 → 新加坡 | — |
| 📘 Meta | select | **⚡ 自动选择** → 日本 → 香港 → 新加坡 | Facebook / Instagram |
| 🎮 Discord | select | **⚡ 自动选择** → 美国 → 日本 → 新加坡 | 语音质量差时换 |
| 🔞 NSFW | select | **⚡ 自动选择** → 美国 → 日本 → 香港 | 各站对地区敏感时单独切 |
| 🐙 GitHub | select | **⚡ 自动选择** → 香港 → 日本 → 新加坡 | clone 慢时换 |
| 🔍 谷歌服务 | select | **⚡ 自动选择** → 香港 → 台湾 → 日本 | 搜索/账号 |
| 📲 谷歌 FCM | select | **DIRECT** → 节点选择 → 香港 | 推送延迟/收不到时切到 🚀 或香港节点 |
| ☁ 微软服务 | select | **DIRECT** → 节点选择 | OneDrive 国际版、365 登录卡住时切 🚀 |
| 🍏 苹果服务 | select | **DIRECT** → 节点选择 | App Store 换区时切 |
| 💳 支付金融 | select | **⚡ 自动选择** → 美国 → 香港 → 新加坡 | 跟着账号地区走，别乱切 |
| 🛒 海外购物 | select | **⚡ 自动选择** → 日本 → 美国 → 香港 | Amazon / eBay |
| 🕹 游戏平台 | select | **DIRECT** → 香港 → 日本 → 美国 | Steam 社区 / PSN / Xbox |
| 📥 下载直连 | select | **DIRECT** → 🚀 | 临时想把 BT 也代理时切 |
| 🛑 广告拦截 | select | **REJECT** → DIRECT | 误杀时切 DIRECT 放行 |
| 🎯 全球直连 | select | **DIRECT** → 🚀 | 一键把所有直连规则翻成代理 |
| 🐟 漏网之鱼 | select | 🚀 → ⚡ → 直连 | 兜底流量 |

`🛑 广告拦截` / `🎯 全球直连` / `📥 下载直连` 三个"开关组"是刻意的设计：
排查误杀或临时反代时改策略组就行，不用动模块、不用重启。

---

## 规则分层

自上而下，命中即停。顺序本身就是设计，改之前先看这个表。

| 层 | 内容 | 去向 | 为什么在这一层 |
|---|---|---|---|
| 1 | `private` 域名/IP、`lan`、`local`、RFC1918 | 全球直连 | 必须最先，否则 NAS / 投屏 / 局域网互访会被拉进内核 |
| 2 | REIJI007 广告表 + `category-ads-all` | 🛑 广告拦截 | 早于一切服务规则，避免"广告域名被某个服务列表捞走" |
| 3 | `Custom_Direct_Domain/IP` | 全球直连 | 自己的白名单优先级最高，用来纠正上游误判 |
| 4 | PCDN、Steam CDN、游戏下载、公共 tracker | 📥 下载直连 | 放在游戏/服务规则之前，否则会被 `steam` / `category-games` 抢走 |
| 5 | `google-cn`、`category-games@cn` | 全球直连 | 国内落地的 Google 资源、国服游戏 |
| 6 | OpenAI / Claude / Gemini / `category-ai-!cn` | 各自 AI 组 | 按服务精确匹配，长尾才给"AI 其他" |
| 7 | 流媒体、音乐、二次元、Bilibili | 各自媒体组 | Netflix/Disney+/HBO/Prime/AppleTV 合并到「🎞 国外媒体」，其余各自留组 |
| 8 | Telegram / X / Meta / Discord / `category-communication` | 社交组 | 域名 + 落地 IP 双写，纯 IP 连接带 `no-resolve` |
| 9 | `category-porn`（NSFW） | 🔞 NSFW | 成人站点对 IP 地区比普通站点敏感，单独一组才能各站各走 |
| 10 | GitHub、微软、苹果、谷歌、FCM、支付、购物、游戏平台 | 各自平台组 | 平台类，默认值按"国内有没有 CDN"决定 |
| 11 | `Custom_Proxy_Domain/IP`、`gfw` | 🚀 节点选择 | 兜"该代理但前面漏了"的域名，不是用来改服务归属 |
| 12 | `cn` 域名 → `cn` IP | 全球直连 | 大陆兜底；先域名后 IP，纯 IP 带 `no-resolve` |
| 13 | `category-entertainment` 长尾娱乐 | 🎞 国外媒体 | 唯一留在兜底位置的大类：上游含 `category-games-!cn`/`bahamut`/`abema`，必须晚于游戏与二次元规则，也要晚于大陆兜底 |
| 14 | `MATCH` | 🐟 漏网之鱼 | 必须最后一条，否则剩余流量走内核默认策略 |

---

## 关键设计取舍

**1. 全量替换 `rules!` / `proxy-groups!`，而不是追加。**
订阅自带的策略组和规则在替换后已无任何引用，留着只会多几十个空转的测速任务。
代价是"订阅方自带的特殊分组会丢"，但对自用场景，可控性比兼容性重要。
节点不受影响：`include-all` 会把 `proxies` 和 `proxy-providers` 里的节点全部收进来。

**2. 不用 `CONFIG_FILE` 切换配置文件。**
`DOWNLOAD_FILE` + `CONFIG_FILE` 的组合多了一个"下载成功"的前置条件，
断网、GitHub 抽风、cron 时间点不对都可能让插件拿着一份过期配置启动。
单文件模块由 OpenClash 自己管理刷新，失败时保留旧文件。

**3. 正则全部 RE2 兼容。**
内核的 `filter` / `exclude-filter` 走 Go regexp，不支持 `(?=...)` / `(?!...)`。
本仓库的"排除"一律交给 `exclude-filter`，不做负向前瞻。

**4. 规则链不依赖 Geo 数据库。**
所有分类都落成 `rule-providers`（mrs），没有 `GEOSITE` / `GEOIP` 规则。
好处是新装路由器 Geo 数据没下全也能起来；代价是首次启动要拉 40 多个规则集，
约十几 MB，之后按 `interval` 增量更新。

**5. DNS 交给 `[YAML]`，插件侧不再插手。**
`ENABLE_CUSTOM_DNS=0` / `CUSTOM_FAKEIP_FILTER=0` 让 `yml_change.sh` 不写 DNS 段，
避免"插件写一遍、模块再覆盖一遍"的不确定行为。Fake-IP 下只配国内 DoH、**不配 fallback**：
非直连域名交给远端节点解析，既无泄露，CDN 命中也比本地解析准。

**6. 旁路由不做 SNAT。**
`BYPASS_GATEWAY_COMPATIBLE` 保持 0（官方指南 `09-settings-dns-ac-ipv6.md` §9.5.1：
这一项只 SNAT "被绕过的转发流量"，代理/内网/路由器自身不受影响）。
只有出现回流异常时才临时置 1。

---

## 常用改动

**加一条规则**：编辑 `src/rules/` 里对应片段，插入 `- DOMAIN-SUFFIX,example.com,🚀 节点选择`，
然后 `bash scripts/build.sh`。注意片段里写裸行，不带缩进——缩进由构建脚本加。

**改某个服务的归属**：先看它落在哪一层。如果只是"这个服务想走日本"，切对应的策略组；
如果它压根没被收录，加在 `80-final.yaml` 的 `Custom_Proxy` 之前。

**去掉广告拦截**：`ADBLOCK=0 bash scripts/build.sh`，会同时剔除规则片段、两个 provider
和 `🛑 广告拦截` 组，产物名不变（覆盖写）。想长期不用就改 `src` 后提交，让 CI 生成无广告版。

**加一个地区组**：在 `30-groups.yaml` 里复制一个 `url-test` 组，改 `name` / `filter`，
再把它加进 `🚀 节点选择` 的 `proxies` 列表，最后在 `🌏 其他地区` 的 `exclude-filter` 里补上关键词，
否则同一个节点会同时出现在两个组里。

**换规则集来源**：`20-providers.yaml` 里每个 provider 就是一条 URL。
`mrs` 换成 `yaml` 时记得同步改 `format` 和 `behavior`。

---

## 校验

```bash
bash scripts/build.sh
python3 scripts/check.py        # 需要 PyYAML: pip install pyyaml
```

`check.py` 盯的是"OpenClash 会静默跳过、内核会直接报错"的那几类问题：

- 首行不是段头（整份文件会被忽略）、缺 `[YAML]` 段
- `[General]` 里出现白名单外的键（`skip General key not allowed`，静默失效）
- `int` / `int_bool` 类型的值不是合法字面量
- `[YAML]` 段解析失败、四个顶层键缺失
- 策略组重名、组内引用不存在的组/节点、规则指向不存在的策略
- `RULE-SET` 引用了未定义的规则集
- `filter` 里出现前瞻断言、正则无法编译
- 最后一条不是 `MATCH`

CI 在每次改 `src/` 后自动跑一遍并回写 `dist/`，所以仓库里的产物始终和源码一致。

---

## 排错

按官方指南的排查顺序来，别跳步。

**第一步：生成调试日志。**
LuCI：服务 → OpenClash → 运行日志 → 调试日志 → 生成日志；
或 SSH：`/usr/share/openclash/openclash_debug.sh`，输出在 `/tmp/openclash_debug.log`。
里面有依赖检查、最终运行配置、防火墙规则、TPROXY 状态，一次就能定位大半问题。

**第二步：确认模块真的生效了。**

```sh
uci show openclash | grep -i overwrite          # 看 enable / config / type / url
ls -l /etc/openclash/overwrite/                 # 看模块文件是否下载成功
grep -n '^rules:' /etc/openclash/config/*.yaml # 运行配置里是不是我们的规则
```

`config` 必须是 `all` 或**完整路径**（`/etc/openclash/config/xxx.yaml`），只写文件名永远匹配不上。

**常见现象对照**：

| 现象 | 大概率原因 | 处理 |
|---|---|---|
| 改完没反应 | 只 SAVE 没重启，或用了 `reload` | 用 `/etc/init.d/openclash restart`；`reload` 只重载防火墙，不会重跑覆写 |
| 启动失败、内核起不来 | Smart 变体但没装 Smart 内核 | 换 Url-test 变体，或先在版本更新里切 Smart 内核 |
| 规则全空、全部走兜底 | 规则集下载失败（DNS 或 GitHub 不通） | 看日志里 provider 相关行；必要时换镜像或先修 DNS |
| 某站点该代理却直连 | 被第 3 层白名单或第 11 层大陆兜底命中 | 用「🎯 全球直连」组临时验证，再决定加白/加黑 |
| 某站点打不开 | 被广告表误杀 | 把「🛑 广告拦截」组切 DIRECT，确认后去改 `20-adblock.yaml` |
| 国内网站变慢 | Fake-IP 下大陆域名也走了代理 | 确认 `CHINA_IP_ROUTE=1`，且 `fake-ip-filter` 没被别的模块覆盖 |
| 局域网设备互访断 | 第 1 层被后续规则覆盖 | 检查是否有模块把 `private` 规则挤到后面 |

**第三步：还不行就查上游。**
插件侧 → [OpenClash Issues](https://github.com/vernesong/OpenClash/issues)；
内核侧 → [Mihomo Issues](https://github.com/MetaCubeX/mihomo/issues)；
字段语义 → [Mihomo Wiki](https://wiki.metacubex.one/config/)。
提 issue 前先搜一遍，附上调试日志里对应的片段。

---

## 已知限制

- **不处理 `proxies` / `proxy-providers`**：节点、订阅、健康检查参数都交给订阅本身。
  想让节点走特定网卡或改 `skip-cert-verify`，请用 `[Overwrite]` 段的 `ruby_map_edit` 单独加。
- **订阅自带的策略组会被清空**：如果你的机场靠某个特定组名做中转链（少见），会失效。
- **首次启动要拉 48 个规则集**：低闪存设备建议开「小闪存模式」前先确认 `/tmp` 够大，
  或把 `interval` 调大、删掉用不上的 provider。
- **Smart 变体不会自动安装内核**：只改配置，不碰二进制。
- **IPv6 变体只改配置**：客户端网关、旁路由 RA 这些必须在系统侧自己配好，
  否则会出现"国内 v6 不通"或"v6 绕过代理"。

---

## 致谢

规则与思路来自这些项目，本仓库只是按自己的使用习惯重新编排：

- [vernesong/OpenClash](https://github.com/vernesong/OpenClash) — 插件本体与覆写模块机制
- [MetaCubeX/meta-rules-dat](https://github.com/MetaCubeX/meta-rules-dat) — geosite / geoip 分类
- [Aethersailor/Custom_OpenClash_Rules](https://github.com/Aethersailor/Custom_OpenClash_Rules) — 直连/代理纠正、Steam CDN 规则
- [Lanlan13-14/Rules](https://github.com/Lanlan13-14/Rules) — PCDN 与游戏规则拆分思路
- [REIJI007/AdBlock_Rule_For_Clash](https://github.com/REIJI007/AdBlock_Rule_For_Clash) — 广告域名表
- [Giveupmoon/OpenClash_Overwrite](https://github.com/Giveupmoon/OpenClash_Overwrite) — 本项目的最初原型

## 许可

MIT。规则数据版权归各上游项目所有，使用时请遵守其各自许可。
