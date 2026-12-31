# 视觉实验：把检查平台当作眼睛

用临时目录中的 UTF-8 TXT 放最小样例，写清视觉目标，尽量同卡对比基准、失败写法和候选写法。以下命令从技能根目录运行，输入建议用绝对路径。

    python scripts/playground.py experiment.txt

每次在输入旁新建 playground-*，保留输入快照。JSON 的 preview 指向本地对照页；views 含 900、375 CSS px 卡面、findings 和报告。用看图工具逐张打开 screenshots[].files 中的 PNG（包括分段），比较对齐、换行、溢出和内容缺失。改源文件再跑，直到达到目标或明确限制。没有读图能力或渲染失败时说明未验证，不凭解析结果宣称成功。

加 --serve 可继续在本机检查平台编辑，等待实际输出的地址，Ctrl+C 停止；网页改动不会自动更新截图。已有缓存可用 --offline。窄卡是网页模拟，不代表 App 实测。实验不写账号、不签验收；正式交付仍按主流程。

## 练习：让「规划」对准首行中心

    [P#center#[E##\text{规划}]]
    [P#center#[E##\text{完美}\qquad\text{规划}\qquad\text{海量记忆}]]
    [P#center#[E##\phantom{\text{海量}}\text{完美}\qquad\text{规划}\qquad\text{海量记忆}]]
    [P#center#[E##\text{完美}\hspace{3em}\text{规划}\quad\text{海量记忆}]]

普通等间距时右边多两个字，中词偏左；第三行用不可见宽度补偿，第四行调间距。两种宽度都要与首行比。即使 findings 为空，第二行仍没达到目标。换词后重新实验。
