# Module: EventBridge + Step Functions - FR-12
# A periodic schedule kicks off the state machine; the workflow calls the retrain
# function with retry + catch. The "only replace the model if F1 does not get worse"
# logic lives in the retrain function itself (lambdas/retrain).

# ---------------------------------------------------------------- Step Functions

resource "aws_sfn_state_machine" "retrain" {
  name     = "skab-retrain-workflow"
  role_arn = aws_iam_role.sfn.arn

  definition = jsonencode({
    Comment = "Periodic retrain loop (FR-12): call the retrain function; only replace the model if F1 does not get worse."
    StartAt = "InvokeRetrain"
    States = {
      InvokeRetrain = {
        Type = "Task"
        Resource = "arn:aws:states:::lambda:invoke"
        Parameters = {
          FunctionName = var.retrain_function_arn
          Payload.$    = "$"
        }
        Retry = [
          {
            ErrorEquals = [
              "Lambda.ServiceException",
              "Lambda.TooManyRequestsException",
              "Lambda.AWSLambdaException",
            ]
            IntervalSeconds = 10
            MaxAttempts     = 2
            BackoffRate     = 2
          }
        ]
        Catch = [
          {
            ErrorEquals = ["States.ALL"]
            Next        = "TrainingFailed"
            ResultPath  = "$.error"
          }
        ]
        Next = "Done"
      }
      Done = {
        Type = "Pass"
        Parameters = {
          message = "Retrain completed"
        }
        End = true
      }
      TrainingFailed = {
        Type = "Fail"
        Error = "RetrainFailed"
        Cause = "Retrain function failed after retries - check CloudWatch logs"
      }
    }
  })
}

# Role for SFN to invoke the retrain Lambda (identity policy, no resource policy needed)
resource "aws_iam_role" "sfn" {
  name = "skab-sfn-retrain-role"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Principal = {
          Service = "states.amazonaws.com"
        }
        Action = "sts:AssumeRole"
      }
    ]
  })
}

resource "aws_iam_role_policy" "sfn_invoke_retrain" {
  name = "invoke-retrain"
  role = aws_iam_role.sfn.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = ["lambda:InvokeFunction"]
        Resource = [var.retrain_function_arn]
      }
    ]
  })
}

# ---------------------------------------------------------------- EventBridge

resource "aws_cloudwatch_event_rule" "retrain_schedule" {
  name                = "skab-retrain-schedule"
  description         = "Model retrain schedule (FR-12)"
  schedule_expression = var.schedule_expression
}

resource "aws_iam_role" "eventbridge" {
  name = "skab-eventbridge-retrain-role"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Principal = {
          Service = "events.amazonaws.com"
        }
        Action = "sts:AssumeRole"
      }
    ]
  })
}

resource "aws_iam_role_policy" "eventbridge_start_sfn" {
  name = "start-retrain-sfn"
  role = aws_iam_role.eventbridge.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = ["states:StartExecution"]
        Resource = [aws_sfn_state_machine.retrain.arn]
      }
    ]
  })
}

resource "aws_cloudwatch_event_target" "retrain" {
  rule = aws_cloudwatch_event_rule.retrain_schedule.name
  arn  = aws_sfn_state_machine.retrain.arn

  role_arn = aws_iam_role.eventbridge.arn
}

# ---------------------------------------------------------------- Variables / Outputs

variable "schedule_expression" {
  description = "EventBridge schedule expression, e.g. rate(7 days) or cron(...)"
  type        = string
}

variable "retrain_function_arn" {
  type = string
}

output "state_machine_arn" {
  value = aws_sfn_state_machine.retrain.arn
}
