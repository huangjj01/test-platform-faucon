# 用纯 Python 的 PyMySQL 冒充 MySQLdb，Django 的 mysql 后端因此不需要编译 mysqlclient。
import pymysql
pymysql.install_as_MySQLdb()
