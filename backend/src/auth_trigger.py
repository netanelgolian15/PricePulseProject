import boto3

cognito = boto3.client('cognito-idp')

# Implements UC-01: User Sign Up (Auto-assign to Users group)
def lambda_handler(event, context):
    if event['triggerSource'] == 'PostConfirmation_ConfirmSignUp':
        cognito.admin_add_user_to_group(
            UserPoolId=event['userPoolId'],
            Username=event['userName'],
            GroupName='Users'
        )
    return event