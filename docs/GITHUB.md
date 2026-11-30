# 仓库与发布

- 仓库：<https://github.com/S-xy111/save-symbiote>
- 默认分支：`main`
- 认证：SSH，走 `ssh.github.com:443`（本机直连 `github.com:22` 不通时用这个端口）
- CI：`.github/workflows/ci.yml`，Ubuntu + Windows × Python 3.9–3.13

## 远端配置

```bash
git remote -v
# origin  ssh://git@ssh.github.com:443/S-xy111/save-symbiote.git
```

如果要换回标准地址（22 端口可用时）：

```bash
git remote set-url origin git@github.com:S-xy111/save-symbiote.git
```

## 日常推送

```bash
git add -A
git commit -m "feat: ..."
git push
```

本机的 `~/.ssh/id_ed25519` 已经在 GitHub 上登记；`~/.ssh/config` 可以为 443 端口加个别名，省得每次写全 URL：

```
Host github.com
  HostName ssh.github.com
  Port 443
  User git
  IdentityFile ~/.ssh/id_ed25519
```

## 发布新版本

```bash
git tag -a v0.1.0 -m "symbiote 0.1.0"
git push --tags
gh release create v0.1.0 --title "v0.1.0" --notes "首个可用版本：inspect/plan/apply/verify/rollback/host + 记事本名单"
```

## 为什么用 gh 建仓

GitHub 不允许通过 SSH 创建仓库（SSH 只做 Git 传输）。本机已登录 `gh`（账号 `S-xy111`），所以建仓用它，推送仍走 SSH：

```bash
gh repo create S-xy111/save-symbiote --public --description "..."
git remote add origin ssh://git@ssh.github.com:443/S-xy111/save-symbiote.git
git push -u origin main
```
