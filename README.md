# Betrayal At Club Low 汉化项目

## 游戏信息
- 原名：Betrayal At Club Low
- 中文名：低调俱乐部的背叛（工作译名）
- 开发与发行：Cosmo D Studios
- 发行平台：Steam（Windows），2022 年 9 月 9 日发售
- 本机 Steam Build ID：10850944
- 引擎：Unity 2021.2.14f1 Mono
- 原语言：英语界面及字幕

## 游戏简介

你扮成披萨外送员，混进由棺材工厂改建的夜店，营救一名险些暴露身份的同伴。七项技能通过可逐面升级的骰子检定，选择与掷骰结果共同决定行动和结局。[Steam 商店](https://store.steampowered.com/app/1885750/Betrayal_At_Club_Low/)

## 汉化目标
- 范围：剧情、界面、检定、场景文字及可辨认的图片文字
- 目标语言：简体中文
- 图片文字翻译：启用

## 图片文字流程
- 图片步骤默认启用，项目设置见 `localization_project.json`。
- 启用时：常规解包 → `game-image-extract` → `game-translate`（常规/图片数据集独立）→ `game-image-repack` → 引擎回填。

## 技术栈
| 环节 | 工具 | 版本 |
|------|------|------|
| 提取 | UnityPy / TypeTreeGeneratorAPI / dnSpy | 1.25.4 / 0.0.10 / 工作区自带版本 |
| 翻译 | game-translate 自定义流程，通过既有 API 优先级 | 术语修订 r2 |
| 回填 | UnityPy、Mono.Cecil、TextMesh Pro 中文回退 | UnityPy 1.25.4 |

## 文本提取
- 剧情、教程、结局和场景说明位于 JSON TextAsset。动作、提示、线索及静态界面还涉及场景和共享资源内的 MonoBehaviour。
- 运行 `survey.py` 检查资源，运行 `extract_text.py` 提取单列 CSV、资源映射和语境。首批共 3,471 条，选定类型的类型树读取错误为 0。
- 映射以 Unity 文件名、PathID 和字段路径标识每处原文。动作名独立写入显示覆盖字段，保留资源内部名。
- 补提取 149 条场景及运行时显示文案。117 条来自绑定到已核实文本显示方法的 UnityEvent 参数，32 条来自程序集显示调用链上的 IL 字符串常量。补充数据集逐处绑定资源键、源文哈希或方法令牌及 IL 偏移，并使用独立翻译状态。内部字段拼接出的显示名另见显示名和界面补译。

- 通过 `extract_display_names.py` 检查技能、状态、骰面、对手及披萨名，确认 319 个序列化字段的位置。对相同显示名去重，保留出现位置。根据原界面和动作语境复用 10 个已审定名称，273 个新名称进入独立翻译子工程。

- `extract_interface_extras.py` 补提取 40 条界面文案，涵盖角色及检定目标名称、组合骰提示、物品获得及失去提示、倒计时标题和一项可视化脚本回退提示。

## 翻译
- 使用既有 API 优先级执行 `game-translate` 自定义工作流。常规文本与图片源文使用独立项目状态。
- 常规术语覆盖 46 批，语义审校覆盖 19 批。重复决定经核对合并，正式术语绑定同一源文快照。
- 150 条随机试译已完成校准，机械诊断为 0。已抽查剧情、选项、快捷键和带富文本图标的任务统计。
- 3,471 条常规译文和 30 条图片译文均完成独立润色、六维审校和定向复查，已正式导出。源文与译文 SHA-256、结构与术语检查记录见两个数据集各自的 `TranslateFiles/reports/final_validation.json`。

- 273 条显示名称通过既有 API 优先级完成术语审校、独立润色、独立审校及正式导出。150 条试译的机械诊断为 0。

- 40 条界面补译沿用既有 API 优先级完成审校并正式导出。源译文指纹、术语及结构检查见 `TranslateFiles/interface-extras/TranslateFiles/reports/final_validation.json`。

## 图片文字提取

- 1,182 个 Texture2D 对象中有 26 个零尺寸字体纹理占位，无像素需要抽取。导出 1,156 张 PNG，按像素去重得到 1,130 张。另核对 266 个 Sprite 的底层纹理和裁剪范围，均解析成功。
- PP-OCRv6 medium 在 CUDA 上完成 1,130 张的扫描。Qwen3-VL 对 365 个候选及抽查图进行了本地推理，记录 356 份复核结论。查看并记录 50 张的视觉决定，其中 4 张存在无法可靠辨认的部分。首测原文收录 30 条已确认文字，对应 40 个位置。
- 天然气警示贴纸的荷兰语原文结合原图及词典核实。[Cambridge 荷英词典](https://dictionary.cambridge.org/dictionary/dutch-english/aardgas)

- 在不覆盖首批译文的情况下，复查菜单、木箱、罐体、杯垫及仪表原图后另建增量数据集。37 条原文覆盖 88 处新增位置，已通过既有 API 路线的独立润色、全文独立审校与正式导出。其原文、译文、确认映射与阶段报告见 `TranslateFiles/image-expansion/`。后续复核已定位《社会》封面、棺木专利图和状态教程图。

- 下一批场景牌与道具新增 48 条，覆盖 53 处文字。图片状态标签另有 16 处位置经原图确认后复用已审定译名。沿用 API 优先级，正文独立审校通过。工作室标志承接已有的两行译文，保留原排版，恢复依据见 `TranslateFiles/image-followup/TranslateFiles/image-text/TranslateFiles/reports/polish_layout_recovery.json`。

- 补查了 49 张候选图，累计记录 161 张视觉决定。其余道具候选包括瓶标、唱片及比赛记分牌。垃圾桶标语同时出现在颜色、发光和法线贴图上，三套位置已按原像素核对。材质编号、商标、素材署名和票面签名沿用原图。

- 唱片、瓶标、网球记分牌和录音带新增 22 条源文，已去除先前审定的重复文本。原文、确认映射、正式译文与校验记录见 `TranslateFiles/image-materials/`。本批使用既有 API 优先级完成独立润色及全文审校，保留录音带系列名和日本酒字标。

- 进一步放大确认了证件、仪表、包装警示和瓶标的细字，并按实际路牌排版复译服务入口。共 13 条、15 处，使用既有 API 优先级独立审校并正式导出。原译文与审阅文件保留，续批证据见 `TranslateFiles/image-labels/`。

- 在新增补扫中，为 774 个原先未进入全量视觉模型复核的贴图建立独立快照。全部经 CUDA PP-OCRv6 medium 扫描，本地 Qwen3-VL 对 774 个候选返回 761 份结果。通过 Unity 网格 UV 和精灵裁剪范围定位实际用到的招牌、旧海报、安全贴纸、唱盘文字、道具钞票及食品标签。44 条新增源文、69 处位置已完成原图确认、API 独立润色与全文审校，见 `TranslateFiles/image-atlas/`。两张旧海报按游戏原图核对，并参照馆藏资料。[消防逃生梯海报](https://www.loc.gov/pictures/item/98516613/) [酒驾海报](https://www.loc.gov/pictures/item/93511155/)

## 回填

- `build_assets.py` 通过资源路径、PathID 和字段路径回填，复读改动字段及贴图像素，校验每个资源文件的对象集合。已通过隔离用例中的正文、静态界面和同尺寸贴图往返校验。
- `FontPatch/build_fonts.ps1` 为 TextMesh Pro 添加中文回退字体，并为含中文的旧版 Unity UI 文本使用本机动态字体。已编译并隔离验证文件安装和原件备份。
- 本机 Steam Build 10850944 已安装并校对 16 个载荷文件的 SHA-256。原有 15 个目标文件备份于 `Repack/LocalTest/InstallReceipt/originals/`。复读安装后的资源，确认 2,052 条对话的原键和指令均与原件一致。
- 图片载荷包含 9 张同尺寸 Texture2D 的 23 处中文，包括俱乐部、舞台、地铁站牌、对战图标、啤酒标签和天然气警示。逐图通过清字与成图静态检查。完整安装记录见 `Repack/LocalTest/static_validation.json`。
- 字体、长段落换行、UI、对白流程和标牌实际显示距离均待用户从 Steam 启动验证。

- 2026-11-28 追加部署 149 条已审校译文，包括 117 个场景事件参数和 32 个运行时 IL 字符串。程序复读全部补译位置并核对本机 4 个更新文件的哈希。上一版备份位于 `Repack/RuntimeSupplement/InstallReceipt/originals/`。

- 主标题贴图已追加部署。保留原立方体边缘、底纹和红灰配色，沿各面透视排印正式译名。清字及成图分别通过视觉检查，UnityPy 复读像素通过，安装后核对 SHA-256。上一版备份位于 `Repack/LogoSupplement/InstallReceipt/originals/`。

- 显示名补丁已安装。程序集仅在确认的 31 个显示读取点调用译名查询，资源名、存档字段和骰面判定继续使用内部原值。构建复读检查全部调用、旧字符串，以及 13 处需保留的图标名称或链接读取，并在独立 .NET 进程执行检查 283 个映射。上一版程序集备份位于 `Repack/DisplayNamesVerified/InstallReceipt/originals/`。

- 原型标题卡《错峰城故事》已回填测试压片、游戏标题及原型说明三处文字。局部清字保留扫描线和原徽标，成图经独立视觉复看，Unity 贴图复读与安装哈希校验通过。上一版共享资源备份位于 `Repack/PrototypeSupplement/InstallReceipt/originals/`。

- 蓝麋鹿罐标、苹果木箱和文尼披萨盒已追加部署。本机安装前逐张核对墨色、方向和保留细节，复读 Unity 像素并验证落盘哈希。对应备份位于 `Repack/BlueMooseSupplement/`、`Repack/CrateSupplement/` 和 `Repack/PizzaCartonSupplement/` 下的 `InstallReceipt/originals/`。

- 已安装 13 张新的中文贴图，涵盖车库牌、关卡提示用的技能和状态截图、对抗标识、压片说明信及棺木专利图。原贴图中的数值、图标、签名及编号保留。前版备份分别位于 `Repack/TutorialSignSupplement/`、`Repack/PaperSupplement/`、`Repack/TutorialStatusSupplement/` 下。

- 《社会》一书的封面书名、副标题及署名已同步汉化颜色与金属度贴图，复看两种材质位置一致。

- `build_interface_extras.py` 已安装界面补译资源和程序集。复读确认 38 处显示读取、16 处原值读取、312 个译名映射及 319 个原始字段值。另校验 14 处 IL 字符串和一项可视化脚本提示。两份更新文件与构建哈希一致，上一版备份位于 `Repack/InterfaceExtras/InstallReceipt/originals/`。

- 工作室徽章、佐尔卢姆棺木广告及结局场景的地面警示共 3 张贴图、10 处文字已回填。局部清字和中文成图通过视觉检查，两份本机资源的哈希已校对。上一版备份见 `Repack/SceneSignsSupplement/InstallReceipt/originals/`。

- 可堆肥物与零废弃标语已同步汉化颜色、发光、法线 3 张贴图。校验中文印字与凹凸位置对齐，复读 3 张 Unity 贴图并核对本机资源哈希。上一版备份见 `Repack/CompostSupplement/InstallReceipt/originals/`。

- 网球记分牌、唱片标签和查德·布鲁普林特的海报已安装。唱片保留原弧形排字与转速分数，海报保留耳机图、标注数字及网格。三张贴图通过清字与成图检查，复读 Unity 像素及本机资源哈希。上一版备份位于 `Repack/MediaSupplement/` 和 `Repack/BlueprintSupplement/`。

- 酒吧菜单与啤酒徽章的 28 处确认文字已安装。菜单的分栏、价格和行线以及徽章杯形、麦穗与年份均保留。被遮挡或低清的菜单小字仍待辨认。上一版备份位于 `Repack/BarMenuSupplement/InstallReceipt/originals/`。

- 已回填两张收音机面板、两张电箱警示贴和重复纸盒，共 5 张贴图、39 处文字。保留仪表针位、刻度、型号及箱面商标。构建复读 Unity 像素并核对本机哈希。上一版备份位于 `Repack/EquipmentSupplement/` 和 `Repack/CabinetSupplement/`。

- 已回填后勤路牌、证件、两张瓶罐图集和收音机导频。证件保留原有照片、签名和遮盖条。罐体保留滴漆及包装商标，瓶标保留主要图案、边框与容量。原游戏与上一版资源备份按阶段保存于 `Repack/`。更新已复读 Unity 资源及本机文件。

- 《社会》一书背面的三首法文歌曲和署名经 API 翻译与独立审校。颜色和发光贴图同步更新，共处理 20 处，保留原音符、谱线和右半封面像素。已复读 Unity 贴图并核对安装哈希。可按馆藏目录核对三首歌曲。[第一首](https://ricercardatalab.cesr.univ-tours.fr/en/works/362/) [第二首](https://ricercardatalab.cesr.univ-tours.fr/en/works/363/) [第三首](https://ricercardatalab.cesr.univ-tours.fr/fr/works/364/)

- 备用灰度对抗标识复用已审定译文「对战」，保留纯黑底色、灰字和对角排版。已通过静态视觉检查、Unity 复读及本机哈希验证。

- 已回填场景工业警示精灵和两张店招、瓶罐图集。对应 10 处可见警示、5 处餐馆和乐器店招牌与饮品标识、16 处食品及香料标签。实机资源备份见 `Repack/SceneHazardSupplement/` 和 `Repack/SceneShopSupplement/`，两批均已进行静态视觉检查、Unity 复读和安装哈希核验。

- 《社会》书封及苹果木箱的两张法线贴图已同步中文，七处浅浮雕字迹从已通过视觉检查的基色字形生成，保留书封纹样和箱板接缝。复读、安装及备份记录见 `Repack/ReliefLetteringSupplement/`。

- 已安装三类旧海报的实际取样版本及狗头像道具钞票的六处正文，对应 36 处印字。保留海报插画、钞票图章、插图、签名、编号和边框。复读、安装及备份记录见 `Repack/ScenePrintSupplement/`。

- 吧台霓虹文字原为立体网格。已用 API 审定译文「鸡尾酒」生成立体中文字形，沿用青色纹理、线缆和金属底板。Unity 复读确认保留 2,126 个原始面并加入 1,764 个中文字面，原资源 ID、材质及包围盒不变。同步安装菜单题头、唱盘文字和鹿群海报，以及纸盒上最后一处低反差啤酒副标。阶段备份见 `Repack/NeonSupplement/`、`Repack/SceneLabelSupplement/` 和 `Repack/CartonMoreSupplement/`。

- 复核关卡道具后，将拉丁彩绘手稿、手写磁带标、报头、调音台、收音机、录音机和电箱标签追加到 API 子工程。37 条经过独立润色及审校，输出及报告见 `TranslateFiles/image-props/`。其中 74 处已在 9 张贴图中回填，保留手稿彩绘、纸面刻线、铭版、刻度和设备商标。信号发生器的一处插口误读由原厂说明确认，已从本次回填移除。备份见 `Repack/PropLabelSupplement/`。[拉丁文经文](https://www.vatican.va/archive/bible/nova_vulgata/documents/nova-vulgata_nt_epist-ii-corinthios_lt.html) [混音器手册](https://www.dj-tech.com/bilder/djtech/DJ-Tech-DIF-1S-User-Manual.pdf) [Radiometer 信号发生器原始资料](https://www.istitutomontani.edu.it/museovirtuale/stereo-generator-type-sgm1-radiometer-copenhagen-no-164752-2a-parte/)

- 信号发生器按原厂面板资料补齐「复合信号输出」「内部调制」「射频电平」等 7 条文字。另复用已审校的调音台、唱盘及导频术语，合计 3 张贴图、15 处标注。源文、译文及校验记录见 `TranslateFiles/image-instrument/`。部署后回读并验证两份 Unity 资源，备份见 `Repack/InstrumentLabelSupplement/InstallReceipt/originals/`。

- 本机最终静态复核以 Steam Build 10850944 为准。38 次安装记录对应的 18 个当前文件均通过 SHA-256 校验，70 个 Unity 贴图对象的像素与已验收成品一致，对应 69 张不同源图。「鸡尾酒」霓虹招牌的中文网格同样从本机回读通过。逐文件和逐贴图证据见 [本机静态校验](TranslateFiles/reports/final_local_validation.json)。

- 主菜单与统计面板的中文方块复现后，Player.log 显示 Unity 无法加载微软雅黑字形。改用嵌入 Unity Resources 的 Noto Sans SC，TextMesh Pro 和旧版 Unity UI 共同使用这份字体。已核对迁移后 2,230 个译文汉字的字形覆盖，以及本机 5 个更新文件的 SHA-256。原件备份位于 `Repack/EmbeddedFont/InstallReceipt/originals/`。字体来源和许可证见 [Google Fonts](https://github.com/google/fonts/tree/main/ofl/notosanssc) 与 [OFL](FontPatch/OFL-NotoSansSC.txt)。

- 实机反馈定位到载入语录的两份副本、排队路人的独立气泡对白，以及用 `RaiseWithID` 显示的三种披萨配方提示。通过既有 API 路线独立润色、审校 47 条译文，另在 16 处完全一致的引语位置复用，合计回读验证 63 处。掷骰面板的技能标题在显示调用前复用已审校的技能名称，保留原逻辑索引。原件备份位于 `Repack/SceneFollowup/InstallReceipt/originals/`。

## 首测方式

在 Steam 库正常启动游戏。查看主菜单和角色创建，再进入序章，检查教程对白、第一次掷骰及对战图标。进场后查看俱乐部、舞台方向标牌及地铁标牌。建议记录出现方框、截断、富文本异常、残余英文或互动停滞的位置。

## 已知问题

- 贴图保留商标、设备型号、签名、序列号及部分原图模糊到无法可靠辨认的背景小字。原图与复核记录保留在图片工程。
- 已定位的运行时提示和界面显示名已回填。中文对白的逐词显示节奏沿用原游戏空格分段行为，需要实机确认。
- 当前手工检查仅覆盖静态资源、字形可用性和安装哈希。游戏流程仍待实机测试。

## 对外发布

- 2026-11-30 发布「低调俱乐部的背叛_子非鱼汉化1.0.zip」，适用 Windows Steam v1.07（Build 10850944）。通过原游戏启动入口运行。[GitHub Release v1.0](https://github.com/zfyu222/betrayal-at-club-low/releases/tag/v1.0)
- 补丁包含 19 个改动后的游戏文件、字体许可及 Windows 安装和卸载脚本。ZIP 内容通过 CRC 与 SHA-256 检查，并从解压目录回放安装和卸载。玩家说明与配置位于本地 `Dispatch/Release/`，发布封面见 [成图](Dispatch/Artwork/title.jpg) 与 [来源](Dispatch/Artwork/source.md)。
- 汉化源码、译文与资源映射在游戏独立仓库维护。原始游戏及本地回填资源不进入公开开发仓库。公开工程构建索引见 [BUILD.md](BUILD.md)。

## 版本记录
- 2026-11-27 - 初始化汉化项目工作区（start-translate skill）
- 2026-11-27 - 完成常规译文与首测贴图，部署 Steam 本机 Build 10850944。
- 2026-11-28 - 合入场景事件与运行时通知补译。全量覆盖审计继续。
- 2026-11-28 - 回填中文立体标题，保留原有贴图与正文载荷。
- 2026-11-28 - 安装显示名称补译及中文原型标题卡。
- 2026-11-28 - 安装中文罐标、木箱和披萨盒，继续复核菜单与其他贴图。
- 2026-11-28 - 回填第二批场景牌、教程图及纸质道具。
- 2026-11-28 - 修正技能图标键，追加状态通知显示名与中文书封。
- 2026-11-28 - 回填角色及检定目标名称、物品通知和倒计时等补译。
- 2026-11-28 - 回填工作室徽章、棺木广告与结局地面警示。
- 2026-11-28 - 同步垃圾桶三张材质、网球记分牌、唱片与 DJ 海报。
- 2026-11-29 - 回填酒吧菜单、啤酒徽章、两种收音机面板及设备警示等贴图。
- 2026-11-29 - 回填后勤入口、证件、瓶罐标签与仪表导频。
- 2026-11-29 - 回填法文古乐谱和备用灰度对抗标识。
- 2026-11-29 - 回填工业警示贴纸、店招和食品及香料瓶罐标签。
- 2026-11-29 - 回填旧海报与道具钞票，并同步书封和木箱的凹凸字样。
- 2026-11-29 - 回填立体霓虹字、菜单题头、唱盘、鹿群海报、彩绘手稿、磁带及设备铭文。
- 2026-11-29 - 补齐仪表和设备标注，完成本机文件及贴图安装复核。
- 2026-11-29 - 修正 Unity 中文字体加载，准备 1.0 首发候选。
- 补译载入语录、排队对白和披萨提示，并修复掷骰面板的英文技能名。
- 2026-11-30 - 在 GitHub 发布 1.0。
