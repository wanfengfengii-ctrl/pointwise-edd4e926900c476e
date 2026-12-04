# 地方文献室馆刊校样服务

文献室接收史志供稿人的原稿，保留导入时的文字和批号。馆员可以改稿，两名文字志愿者也可以按先前领取的稿版补交批注。晚班按签号领取签出时的校样，并可凭指定旧签开启复校。

## 运行

使用 Python 3.11 标准库。从项目根目录运行：

```sh
python3 -B -m intake.http_service --database library.sqlite3 --port 8765
python3 -B check_project.py
python3 -B -m unittest discover
python3 -B -m tests.test_workday
```

第一条命令启动本地服务，默认监听 `127.0.0.1`，数据库使用指定的文件。其余命令分别运行标准回归入口、完整 unittest 套件和独立的一日演示。`check_project.py` 由控制台物化项目时提供。测试和演示各用自己的临时库及系统分配的本机端口。服务启动只初始化所需表，重启使用同一文件可续做，样例由演示显式提交。

## HTTP 接口

POST 发送 UTF-8 `application/json` 对象。成功创建返回 201，查询返回 200。路径中的稿号、轮号、修订号和签号是响应给出的正整数。下表用 `{e}` 表示稿号，`{r}` 表示轮号，`{v}` 表示修订号，`{p}` 表示签号。

| 方法及路径 | 请求及结果 |
|---|---|
| `POST /editions/import` | `batch` 和 `text`，或 `batch` 和 `content_b64`。后者为原始 UTF-8 字节的标准 Base64。返回 `edition_id`、`revision`。 |
| `POST /editions` | 在导入请求上加 `participants` 字符串数组，一次导入并开轮，另返回 `round`。 |
| `GET /editions/{e}/import` | 返回原件的 `edition_id`、`batch` 和 `text`。 |
| `POST /editions/{e}/rounds` | `revision_id` 为同稿起始稿版，`participants` 为必需成员名单。返回轮次并将它登记为该稿当前轮。 |
| `GET /editions/{e}/rounds/current`、`GET /rounds/{r}` | 返回 `round_id`、`edition_id`、`start_revision_id`、`participants` 和可选复校依据 `correction`。 |
| `POST /editions/{e}/edits` | `base_revision_id`、`operation`、`start`、`end`，加操作所需的 `text` 或 `target`。返回新修订。 |
| `GET /editions/{e}/revisions/current`、`GET /editions/{e}/revisions/{v}` | 返回修订的 `edition_id`、`revision_id`、`parent_revision_id` 和 `text`。 |
| `POST /editions/{e}/annotations` | `author`、所见 `revision_id`、`start`、`end`、`note`。返回 `annotation_id`。批注归该稿当前轮。 |
| `GET /rounds/{r}/review/{v}` | 返回 `round_id`、`edition_id`、`revision_id`、`text` 和 `annotations`。每条批注含 `annotation_id`、`author`、`source_revision_id`、`original_range`、`note`、`ranges`、`status`。 |
| `POST /rounds/{r}/decisions` | `reviewer`、`revision_id`、`decision`。同一成员在同轮同版重交时更新该席结论，返回该记录。 |
| `GET /rounds/{r}/decisions/{v}` | 返回该轮该版已登记的 `decisions`。 |
| `POST /rounds/{r}/proofs` | `revision_id`。若缺席，返回 200 与 `status: pending`、`missing`。签出时返回 201 与 `status: signed`、`proof`。 |
| `GET /proofs/{p}` | 读取 `{proof_id, snapshot}`。快照包括签时正文、批注、结论、轮次与起始修订、导入批号及复校出处。 |
| `POST /proofs/{p}/claim` | 发送 `{}`。返回 200 与 `proof`、`receipt`。`receipt` 含 `proof_id`、`first_claimed_at`，重领保持原值。 |
| `POST /proofs/{p}/reproofs` | `reason` 为勘误说明。按所选旧签开启复校并返回新轮。旧签修订是起始依据，成员沿用旧签轮的名单。 |
| `GET /proofs/{p}/replacement` | 用实际更正签号查询 `old_proof_id`、`new_proof_id` 和 `round_id`。 |

编辑区间从零开始，按 Unicode 码点计，右端不包含。`insert` 使用等长边界 `start == end` 和非空 `text`，可在末尾插入。`replace` 使用非空区间和非空 `text`，`delete` 使用非空区间。`move` 的 `target` 在剪出后正文中计数，`copy` 的 `target` 在操作前正文中计数。两者的目标可位于相应正文末尾。全文删空后，可以在位置 0 继续插入。每次成功编辑产生一版，历史稿仍可按号读取。

批注在所见版登记非空选区，查询时按目标版顺序返回实际留存字位的连续半开区间。移动保留原字位，复制、插入、替换产生新字位。`status` 为 `完整`、`部分已删` 或 `全部已删`，最后一种的 `ranges` 为空。校样查询和签出可以指定同稿历史版。签出的内容取决于当时该轮指定版的正文、投影及结论，后续编辑和变更结论不影响原签件。复校沿用同稿的当前编辑头继续编辑，复校新签与更正关系一起提交。

错误响应形如 `{"error": {"code": "stale_revision", "message": "..."}}`。无效坐标、输入和异稿修订为 400，非成员为 403，未知记录为 404，旧编辑基准为 409。失败请求不改变业务状态。空白原稿、批号、成员名、批注、结论和勘误说明均拒绝。成员名去除两端空白后区分大小写，并在同一轮内唯一。

## 一日演示

`examples/workday.json` 是有限的演示输入。早班导入 `ABC` 并办理审校。搬移和复制后正文成为 `ABCA`，两位志愿者分别提交原稿上的 `AB` 选区。两条批注在签件上均落在 `B` 和末字 `A`。晚班以该签件开复校，删除末字并签出更正件。演示核对两份冻结校样、实际更正关系与重启后原首领回执，结果来自 HTTP 响应。
