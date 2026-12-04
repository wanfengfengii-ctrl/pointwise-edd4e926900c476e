# 馆刊纸样留存

馆台按 README.md 的接口签出校样并办理复校。纸样单中的旧签和更正签以更正签的直接复校关系为准。电子领样继续走原接口，独立于纸样实交。纸样实交由印务台登记，登记成立即算交出。

## 办理接口

沿用原 JSON 调用约定。组号 `group_id`、单号 `order_id`、归并号 `merge_id`、实交办理号 `delivery_id` 由 1 至 64 个 ASCII 字母、数字、下划线或连字符组成，区分大小写。签号是原服务返回的正整数。`a` 代表甲台，`b` 代表乙台。

| 办理处与请求 | 请求和成功结果 |
| --- | --- |
| 馆台 `POST /sample-groups` | 提交 `group_id`、`old_proof_id`、`new_proof_id`。装妥时回 `group_id`、`status: ready` 和 `orders`。两张单各含 `order_id`、`station`、`proof_id`。首次装妥返回 201，原参复领返回 200。装单待核返回 202，同号同参可续办。 |
| 印务台 `POST /sample-orders/{order_id}/deliveries` | 提交 `delivery_id`。实交返回 200 和 `receipt`，其中有 `order_id`、`station`、`proof_id`、`delivery_id`。办理号在该台内标识本次实交，原号同参返回同一原执。 |
| 馆台 `POST /sample-groups/{group_id}/merges` | 对已装妥组提交 `merge_id`。返回该笔归并的裁决或待核进度。 |
| 馆台 `GET /sample-groups/{group_id}/merges/{merge_id}` | 读取馆台已知的进度或原裁决。查询本身不办理归并。 |

归并响应携带 `group_id` 和 `merge_id`。待核返回 202 与 `status: pending`。成功返回 200 与 `status: merged`，`receipts` 列裁决所认回的零或一份原执，`remaining` 为裁决时保留的甲台单或 `null`。已交两份返回 409 与 `status: rejected`，`receipts` 保存两份原执，`remaining` 为 `null`。归并的终局按原号复领。其他冲突返回 409，包括重复入组、两签无直接复校关系、已受理号改参、同组另起归并或失格单首次实交。未知引用返回 404。业务字段格式错误返回 400。普通错误沿用原 `error` 对象。

## 请求场景

每个场景分别从「桥」签出旧样，再从该签开复校，将正文改为「渡」后签出更正样。用实际返回的签号提交 `POST /sample-groups`。例如两签号为 1 和 2 时，请求为 `{"group_id":"bridge","old_proof_id":1,"new_proof_id":2}`。下列请求中的单号取装妥响应。归并请求可用 `{"merge_id":"combine-1"}`，实交请求可用 `{"delivery_id":"retain-1"}`。

- 装妥后直接归并。成功后关闭馆台，甲台用原更正签单实交并按原办理号复领。乙台此时才提交的旧签单返回 409。
- 乙台先为旧签实交，连接在台端受理后丢弃回包。暂时停乙台，再向馆台请求归并。证据未明时返回 202，即使反复查单也保持待核，另组仍可实交。恢复乙台后以原参续办，结果认回乙台旧签原执。甲台首次请求返回 409，乙台重开后按原办理号取回同一原执。若先实交的是甲台，也应认回甲台原执并挡住乙台首次交件。
- 两台先独立实交，再办归并，返回 409 并列出两份原执。重开后两个实交原号和归并原号都能读回各自的结果。另用新组让甲台的首次请求与归并交错。若乙已实交，甲也先交成，就按两件拒并。若先完成一件归并，甲不能再首交。期间尚未确定的请求可待核。
- 用两份确已签出但没有直接复校关系的签号登记，返回 409，两台均无可用留样单。再次以原电子入口领取有效组的两份签件，返回各自的冻结正文和电子首领。

## 启动和核验

馆台与印务台可分别重开，沿用各自的文件和端口。使用 Python 3.11，从仓库根目录分开启动。

```sh
python3 -B -m issue.sample_station --station a --database press-a.sqlite3 --port 18761
python3 -B -m issue.sample_station --station b --database press-b.sqlite3 --port 18762
python3 -B -m correction.sample_desk --database desk.sqlite3 --port 8765
```

馆台默认使用以上印务地址，可用 `--station-a` 和 `--station-b` 另设本机地址。两个印务进程及馆台分别使用自己的 SQLite 文件。三个入口都可查询 `/ready` 检查对应进程是否就绪。印务台初始版本只提供就绪接口。

`python3 -B -m tests.test_sample_transport` 用三个临时库启动服务，经原 HTTP 接口得到两份签件和复校关系，并检查站台断联、丢回包及重开。`SampleTransportTests` 可复用 `proof_pair()` 生成签件。三个节点的 `stop()`、`start()` 保留其原库和端口。`drop_next_reply(method, path)` 让下一次匹配的请求照常执行并丢弃响应。

`.pointwise-runtime.json` 的 API 启动入口保留 `${POINTWISE_HOST}`、`${POINTWISE_PORT}` 和 `/ready`。交付时 `verify` 须覆盖原回归和纸样归并的实际请求，核验失败以非零状态退出。`demo` 展示实际办理响应，两处印务台可由演示按需启动。
