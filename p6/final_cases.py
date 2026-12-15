"""Original acceptance fixtures for three product types."""


def spec_for(case):
    name, requirements, stages = CASES[case]
    return {
        "spec_id": f"SPEC-{case.upper()}", "title": name,
        "description": "；".join(requirements), "template_id": f"TPL-{case.upper()}",
        "requirements": [
            {"requirement_id": f"FR-{i}", "title": title, "description": title,
             "acceptance_ids": [f"AC-{i}"]}
            for i, title in enumerate(requirements, 1)
        ],
        "stages": [
            {"stage_id": f"S-{i}", "name": title, "role": role, "deliverable": artifact,
             "depends_on": [f"S-{item}" for item in needs],
             "requirement_ids": [f"FR-{item}" for item in covers],
             "acceptance_ids": [f"AC-{item}" for item in covers],
             "acceptance_criteria": [requirements[item - 1] for item in covers],
             "test_ids": [f"TEST-{item}" for item in covers]}
            for i, (title, role, artifact, needs, covers) in enumerate(stages, 1)
        ],
    }


CASES = {
    "chat": ("即时聊天", ("重复消息只保存一次", "同一会话按发送时间排序"), (
        ("确认消息与会话契约", "architect", "消息设计记录", (), (1, 2)),
        ("拆解去重与会话排序", "developer", "消息处理交付说明", (1,), (1, 2)),
        ("验证幂等与顺序", "tester", "消息验收报告", (2,), (1, 2)),
        ("确认聊天交付", "reviewer", "聊天交付记录", (3,), (1, 2)),
    )),
    "community": ("内容社区", ("草稿不进入公开流", "同一用户重复收藏只计一次"), (
        ("确定草稿与发布状态", "architect", "发布规则", (), (1,)),
        ("设计收藏唯一键", "architect", "收藏契约", (), (2,)),
        ("联调公开流和收藏", "developer", "接口交付清单", (1, 2), (1, 2)),
        ("验证可见性与收藏计数", "tester", "社区验收报告", (3,), (1, 2)),
        ("复核社区交付", "reviewer", "社区交付记录", (4,), (1, 2)),
    )),
    "game": ("雪灯巡夜 · 2D 游戏", ("玩家移动不能越出雪径", "耗尽灯油时结束，重新开局恢复灯油"), (
        ("定义移动与地图边界", "architect", "输入及坐标规则", (), (1,)),
        ("定义灯油与回合状态", "designer", "游戏状态机", (), (2,)),
        ("联调移动、熄灯与重开", "developer", "核心循环交付清单", (1, 2), (1, 2)),
        ("运行边界和重开回归", "tester", "核心循环验收报告", (3,), (1, 2)),
        ("归档核心循环和输入说明", "developer", "核心循环验收清单", (4,), (1, 2)),
        ("复核游戏核心循环交付", "reviewer", "游戏验收签收记录", (5,), (1, 2)),
    )),
}


def chat_messages(messages):
    unique = {}
    for message in messages:
        unique.setdefault((message["room"], message["id"]), message)
    return sorted(unique.values(), key=lambda row: (row["room"], row["time"], row["id"]))


def public_feed(posts):
    return [post["id"] for post in posts if post["published"]]


def count_favorites(favorites):
    return len({(user, post) for user, post in favorites})


def game_tick(position, oil, move, *, reset=False):
    if reset:
        return 2, 3, "playing"
    if oil == 0:
        return position, 0, "ended"
    return max(0, min(4, position + move)), oil - 1, "ended" if oil == 1 else "playing"


def acceptance(case, broken):
    if case == "chat":
        a = {"room": "A", "id": "1", "time": 1}
        b = {"room": "A", "id": "2", "time": 2}
        messages = [b, a, a]
        checks = [(messages, len(chat_messages(messages)), 2),
                  (messages, [m["id"] for m in chat_messages(messages)], ["1", "2"])]
    elif case == "community":
        posts = [{"id": "note", "published": True}, {"id": "draft", "published": broken}]
        favorites = [("ann", "note"), ("ann", "note")]
        checks = [(posts, public_feed(posts), ["note"]), (favorites, count_favorites(favorites), 1)]
    else:
        move = {"position": 4, "oil": 3, "move": 1}
        terminal = game_tick(2, 1, 0)
        restart = game_tick(*terminal[:2], 0, reset=True)
        checks = [(move, game_tick(**move)[0], 4),
                  ({"oil": 1, "restart": True}, [terminal[-1], list(restart)], ["ended", [2, 3, "playing"]])]
    return [
        {"acceptance_id": f"AC-{index}", "name": CASES[case][1][index - 1],
         "input": inputs, "actual": actual, "expected": expected, "passed": actual == expected}
        for index, (inputs, actual, expected) in enumerate(checks, 1)
    ]
