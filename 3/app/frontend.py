import os
import socket

from flask import Flask, jsonify
from redis import Redis
from redis.exceptions import RedisError


app = Flask(__name__)
redis = Redis(host="redis", socket_connect_timeout=0.6, socket_timeout=0.6)


def identity():
    return {
        "node": os.getenv("SWARM_NODE", "unassigned"),
        "task": socket.gethostname(),
        "version": os.environ["APP_VERSION"],
    }


@app.get("/health")
def health():
    return jsonify(identity())


@app.get("/")
def index():
    try:
        request_number = redis.incr("shop:requests")
    except RedisError as error:
        return jsonify({**identity(), "error": type(error).__name__}), 503
    return jsonify({**identity(), "requests": request_number})


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
