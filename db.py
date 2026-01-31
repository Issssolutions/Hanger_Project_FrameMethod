# db.py
import mysql.connector

def get_db():
    return mysql.connector.connect(
        host="localhost",
        user="root",
        password="isss@123",
        database="hanger_detection",
        autocommit=True,
        connection_timeout=10
    )


# def get_db():
#     return mysql.connector.connect(**db_config)
