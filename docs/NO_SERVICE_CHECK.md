- Check xem còn service nào đang chạy không

```
aws sts get-caller-identity          # biết đang ở account nào
aws lambda list-functions --region ap-southeast-2
aws dynamodb list-tables --region ap-southeast-2
aws s3api list-buckets --query "Buckets[?contains(Name,'skab')].Name"
aws iot list-things --region ap-southeast-2
aws sns list-topics --region ap-southeast-2
aws apigateway get-rest-apis --region ap-southeast-2
aws cloudfront list-distributions
aws sqs list-queues --region ap-southeast-2
aws logs describe-log-groups --log-group-name-prefix /aws/lambda/ --region ap-southeast-2
aws cloudwatch describe-alarms --region ap-southeast-2
aws iam list-roles --query "Roles[?starts_with(RoleName,'skab')]"
aws budgets describe-budgets --account-id <ACCOUNT_ID> --region ap-southeast-2
```