# 发布到 GitHub

这台机器直连 GitHub 会被重置（`api.github.com`、`crates.io` 都连不上，只有代理型 web_fetch 能出去），所以仓库已经在本地 `git init` 并提交好，**推送这一步需要你在有网络的机器上执行**，或者直接把整个目录拖进 GitHub 网页上传。

## 方式一：本机推送（推荐）

先在 GitHub 建一个空仓库（不要勾选 README / .gitignore / License），然后：

```bash
cd save-symbiote
git remote add origin git@github.com:<你的账号>/save-symbiote.git
git branch -M main
git push -u origin main
```

用 HTTPS 也行：

```bash
git remote add origin https://github.com/<你的账号>/save-symbiote.git
```

## 方式二：打包带走

```bash
cd save-symbiote
git bundle create ../save-symbiote.bundle --all
```

把 `save-symbiote.bundle` 拷到有网的机器：

```bash
git clone save-symbiote.bundle save-symbiote
cd save-symbiote
git remote set-url origin git@github.com:<你的账号>/save-symbiote.git
git push -u origin main
```

## 推送后要做的三件事

1. **开 Actions**：仓库 Settings → Actions → Allow all actions，`ci.yml` 会跑 Ubuntu/Windows × Python 3.9–3.13。
2. **打 tag**：`git tag -a v0.1.0 -m "first release" && git push --tags`，然后发 Release，附上 `pipx install git+https://github.com/<账号>/save-symbiote.git` 的安装说明。
3. **开 Issues 模板**：至少留一个"迁移前请附 `symbiote inspect` 输出（隐去 UUID）"的提示，否则没法远程判断问题。

## 为什么不能在这里自动化

- `git push` 走 443 到 github.com，本机测试结果为连接被重置；
- 没有配置代理（`HTTP_PROXY` 为空、`netsh winhttp` 直连、常见本地代理端口都不通）；
- 因此本仓库只做到 `git init` + 本地提交，远端操作留给有网络的机器。
