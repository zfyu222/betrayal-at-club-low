# 构建汉化工程

本文以 Windows Steam 版 v1.07（Build 10850944）为输入。将本仓库放在 [StaticHanHua](https://github.com/zfyu222/StaticHanHua) 的 `Projects/betrayal-at-club-low/`，以便脚本找到 `Tools/localization/`、`Tools/image_text/` 及 `Tools/AINiee/`。将 `Game/` 连接到本机原版安装目录，所有生成物输出到 `Repack/`。

## 译文与资源定位

- [常规译文](betrayal-at-club-low_text_translated.csv) 与 [资源映射](betrayal-at-club-low_text.mapping.json)。
- [场景事件和运行时译文](betrayal-at-club-low_runtime_text_translated.csv) 与 [资源映射](betrayal-at-club-low_runtime_text.mapping.json)。
- [显示名](betrayal-at-club-low_display_names_text_translated.csv) 与 [资源映射](betrayal-at-club-low_display_names_text.mapping.json)。
- [补充界面译文](betrayal-at-club-low_interface_extras_text_translated.csv) 与 [资源映射](betrayal-at-club-low_interface_extras_text.mapping.json)。
- [首批图片译文](betrayal-at-club-low_images_text_translated.csv)、[图片坐标](betrayal-at-club-low_images_text.mapping.json) 和 [后续图片批次](TranslateFiles/)。

- [载入语录、排队对白及配方提示](TranslateFiles/scene-followup/betrayal-at-club-low_scene_followup_text_translated.csv) 与 [资源映射](TranslateFiles/scene-followup/betrayal-at-club-low_scene_followup_text.mapping.json)。

## 提取、构建与检查

1. 使用 Python 3.12、UnityPy、Pillow、fontTools 及 Brotli。用 [extract_text.py](extract_text.py)、[extract_runtime_text.py](extract_runtime_text.py)、[extract_display_names.py](extract_display_names.py)、[extract_interface_extras.py](extract_interface_extras.py) 从相同 Build 的原版 Unity 资源和托管程序集重提源文。公开仓库保留映射，首次提取请在临时项目副本运行，并核对重提的映射与公开快照。
2. 执行 `python build_assets.py --output Repack/text` 回填常规译文。用 [build_runtime.py](build_runtime.py)、[build_display_names.py](build_display_names.py) 和 [build_interface_extras.py](build_interface_extras.py) 依次追加运行时事件、显示名称与界面。程序集回填需要 .NET SDK 与项目文件指定的 Mono.Cecil。
3. 用 [export_textures.py](export_textures.py) 导出本机原图，按 [工程 README](README.md) 各批的顺序复现清字、排印和预览。贴图回填入口为 `python build_assets.py --textures-only --image-manifest <已通过静态验收的图片清单> --output Repack/image`。完整重建还需本地生成的清字底图、视觉确认及图片清单。原始图与逐图工作目录保留在本地。立体招牌的入口见 [neon_sign_mesh.py](neon_sign_mesh.py)。
4. 从 [Google Fonts](https://github.com/google/fonts/tree/main/ofl/notosanssc) 获取 Noto Sans SC 变量 TTF。合并各资源阶段后，从合并的游戏数据目录构建字体资源，再用原版 Managed 目录构建字体程序集。

   ```powershell
   python FontPatch/embed_font.py --data '<合并后的游戏数据目录>' --font '<NotoSansSC[wght].ttf>' --output 'Repack/font/Betrayal At Club Low_Data'
   ./FontPatch/build_fonts.ps1 -Managed '<原版 Managed 目录>' -Output 'Repack/font/Betrayal At Club Low_Data/Managed'
   ```

5. 在前述文本与程序集阶段之后，用 [scene_followup.py](scene_followup.py) 构建场景补译。对已应用界面补译的程序集追加掷骰标题翻译。

   ```powershell
   python scene_followup.py --data '<合并后的游戏数据目录>' --output 'Repack/scene/Betrayal At Club Low_Data'
   dotnet run --project RuntimePatch/DisplayNames.csproj -- '<上阶段 Assembly-CSharp.dll>' --skill-title '<输出 Assembly-CSharp.dll>'
   ```

6. 构建脚本重新加载 Unity 资源核对文本、贴图和字体；[install_patch.py](install_patch.py) 备份并校验实际写入的载荷。安装前先在隔离副本验证，运行时字体和布局另在游戏里查看。字体许可见 [OFL](FontPatch/OFL-NotoSansSC.txt)。

玩家版入口见 [GitHub Releases](https://github.com/zfyu222/betrayal-at-club-low/releases/)。
