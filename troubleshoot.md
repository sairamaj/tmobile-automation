aws s3api list-objects-v2 --bucket fairline-billbucket-buwhslmblo20 --region us-west-2 --query "Contents[].Key"
aws logs tail /aws/lambda/fairline-ProposalFunction-kmTTDBl7aLFO --region us-west-2 --since 1h
aws dynamodb get-item --table-name TMobile --region us-west-2 --key '{"Name":{"S":"Bills"},"Type":{"S":"Status_Jul2026"}}'can 