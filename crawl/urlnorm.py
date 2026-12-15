# -*- coding: utf-8 -*-
r"""采集入库前的 PDF 链接规范化。

爬虫从页面 JS 里抓链接时，常把转义形态整段带进来，例如：

  https://www.siglent.com/support/resource/\"https:\/\/siglent.oss-cn-shenzhen.aliyuncs.com\/document\/A.pdf
  https://www.siglent.com/support/resource/\"\/wp-content\/uploads\/2024\/12\/B.pdf
  https://www.santak.com.cn/page/\u002F\u002Fosscn.santak.com.cn\u002F...
  https://source.hongfa.com/pdf/web/viewer.html?file=\Uploads\Down\B1035.pdf

这里统一还原成真实地址。无法判定时原样返回，绝不凭空造链接。
"""
import re

_PREFIX_HOST = re.compile(r"^(https?://[^/]+)")


def normalize_pdf(u):
    if not isinstance(u, str):
        return u
    s = u.strip()
    if not s:
        return s
    if "\\" not in s and "u002F" not in s and "u002f" not in s:
        return s

    host_m = _PREFIX_HOST.match(s)
    host = host_m.group(1) if host_m else ""

    # 1) JS unicode 转义：\u002F -> /
    if "u002F" in s or "u002f" in s:
        s = s.replace("\\u002F", "/").replace("\\u002f", "/")

    # 2) 截断掉误拼的前缀，取第一个转义引号之后的内容
    idx = s.find('\\"')
    if idx >= 0:
        s = s[idx + 2:]

    # 3) 反斜杠转义还原
    s = s.replace("\\/", "/").replace("\\\\", "/")
    s = s.replace("\\", "/")
    s = s.strip().strip('"').strip("'")

    # 4) 山特这类：https://host/page///osscn.santak.com.cn/xxx
    m = re.search(r"(osscn\.santak\.com\.cn/.*)$", s)
    if m:
        return "https://" + m.group(1)

    # 5) 宏发查看器：viewer.html?file=\Uploads\Down\x.pdf 已还原为 /Uploads/Down/x.pdf
    if "viewer.html?file=" in s:
        s = re.sub(r"(\?file=)/{2,}", r"\1/", s)

    if s.startswith("http://") or s.startswith("https://"):
        return s
    if s.startswith("/") and host:
        return host + s
    return u


if __name__ == "__main__":
    for t in [
        'https://www.siglent.com/support/resource/\\"https:\\/\\/siglent.oss-cn-shenzhen.aliyuncs.com\\/document\\/A.pdf',
        'https://www.siglent.com/support/resource/\\"\\/wp-content\\/uploads\\/2024\\/12\\/B.pdf',
        'https://www.santak.com.cn/page/\\u002F\\u002Fosscn.santak.com.cn\\u002F%E5%B1%B1.pdf',
        'https://source.hongfa.com/pdf/web/viewer.html?file=\\Uploads\\Down\\B1035.pdf',
        'https://siglent.oss-cn-shenzhen.aliyuncs.com/document/ok.pdf',
    ]:
        print(normalize_pdf(t))