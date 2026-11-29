docker compose -f existing/dynamodb/docker-compose.yaml down
Remove-Item existing\dynamodb\docker\dynamodb\shared-local-instance.db
Remove-Item -Recurse -Force outbox -ErrorAction SilentlyContinue
docker compose -f existing/dynamodb/docker-compose.yaml up -d
python -m fairline.local init
python -m fairline.local seed