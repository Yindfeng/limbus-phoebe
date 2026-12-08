# 安装器源码

v0.4.2 使用独立的 Python 安装脚本，不使用 BepInEx，不需要编译 C# 或安装外部 Python。发行包附带 CPython 3.13.0 Windows x64 运行环境；许可证保留在发行包的 Runtime/LICENSE.txt。

- install.py：资源校验、安装、备份和还原。
- audio_patch.py：按目标事件替换接收者本地语音，不用整库覆盖其他角色。
- Installer / Uninstaller：Windows 批处理入口，使用时添加 .bat 后缀。
- manifest.json：资源路径、预期哈希和可接受的原资源版本。

这些脚本直接解释运行，没有本项目的二进制编译步骤。仓库源码与 Release 安装包中的对应文件一致；完整视觉、音频数据及运行环境请下载 Release，仓库的 Code ZIP 不是安装包。

发行包的 Runtime/Lib 是已展开的标准库，Runtime/python313._pth 指向 Lib、DLLs 和包根目录。准备完整发行目录后，直接将整个 Mod 文件夹压缩为 ZIP，不再嵌套标准库 ZIP。SHA256SUMS.txt 对应本次 Release 文件。

legacy/bepinex 保存旧测试版的安装源码，供追溯；不用于 v0.4.2。
