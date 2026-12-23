"""列表接口的分页。query 参数是 page 和 size，单页最多 20 条，默认 10。

DRF 默认的分页类读的是 page_size 这个参数名，这里改成 size 是为了跟前端现有请求对齐。
"""

from rest_framework.pagination import PageNumberPagination


class StandardPagination(PageNumberPagination):
    page_size = 10
    page_query_param = 'page'
    page_size_query_param = 'size'
    max_page_size = 20
