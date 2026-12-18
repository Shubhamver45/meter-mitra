import * as path from 'path';
import * as cdk from 'aws-cdk-lib';
import * as apigwv2 from 'aws-cdk-lib/aws-apigatewayv2';
import * as apigwv2Integrations from 'aws-cdk-lib/aws-apigatewayv2-integrations';
import * as dynamodb from 'aws-cdk-lib/aws-dynamodb';
import * as events from 'aws-cdk-lib/aws-events';
import * as targets from 'aws-cdk-lib/aws-events-targets';
import * as iam from 'aws-cdk-lib/aws-iam';
import * as lambda from 'aws-cdk-lib/aws-lambda';
import * as s3 from 'aws-cdk-lib/aws-s3';
import * as sns from 'aws-cdk-lib/aws-sns';
import { Construct } from 'constructs';

export class MeterMitraStack extends cdk.Stack {
  constructor(scope: Construct, id: string, props?: cdk.StackProps) {
    super(scope, id, props);

    const photosBucket = new s3.Bucket(this, 'MeterPhotosBucket', {
      blockPublicAccess: s3.BlockPublicAccess.BLOCK_ALL,
      encryption: s3.BucketEncryption.S3_MANAGED,
      enforceSSL: true,
      removalPolicy: cdk.RemovalPolicy.DESTROY,
      autoDeleteObjects: true,
      lifecycleRules: [{ expiration: cdk.Duration.days(30) }],
      cors: [
        {
          allowedMethods: [s3.HttpMethods.PUT, s3.HttpMethods.GET],
          allowedOrigins: ['*'],
          allowedHeaders: ['*'],
          maxAge: 3000,
        },
      ],
    });

    const usersTable = new dynamodb.Table(this, 'UsersTable', {
      partitionKey: { name: 'userId', type: dynamodb.AttributeType.STRING },
      billingMode: dynamodb.BillingMode.PAY_PER_REQUEST,
      removalPolicy: cdk.RemovalPolicy.DESTROY,
    });

    const readingsTable = new dynamodb.Table(this, 'ReadingsTable', {
      partitionKey: { name: 'userId', type: dynamodb.AttributeType.STRING },
      sortKey: { name: 'timestamp', type: dynamodb.AttributeType.STRING },
      billingMode: dynamodb.BillingMode.PAY_PER_REQUEST,
      removalPolicy: cdk.RemovalPolicy.DESTROY,
    });

    const tariffsTable = new dynamodb.Table(this, 'TariffsTable', {
      partitionKey: { name: 'tariffId', type: dynamodb.AttributeType.STRING },
      sortKey: { name: 'effectiveFrom', type: dynamodb.AttributeType.STRING },
      billingMode: dynamodb.BillingMode.PAY_PER_REQUEST,
      removalPolicy: cdk.RemovalPolicy.DESTROY,
    });

    const alertsTopic = new sns.Topic(this, 'AlertsTopic', {
      displayName: 'Meter Mitra Alerts',
    });

    const backendCode = lambda.Code.fromAsset(path.join(__dirname, '../../backend'), {
      exclude: ['tests', 'local_uploads', 'local_data.json', '__pycache__', '*.pyc'],
    });

    const commonEnv = {
      USERS_TABLE: usersTable.tableName,
      READINGS_TABLE: readingsTable.tableName,
      TARIFFS_TABLE: tariffsTable.tableName,
      PHOTOS_BUCKET: photosBucket.bucketName,
      ALERTS_TOPIC_ARN: alertsTopic.topicArn,
      AUTH_SECRET: `${this.stackName}-${this.account}-${this.region}`,
      BEDROCK_MODEL_ID: 'apac.anthropic.claude-3-5-sonnet-20241022-v2:0',
    };

    const apiFn = new lambda.Function(this, 'ApiLambda', {
      runtime: lambda.Runtime.PYTHON_3_12,
      handler: 'lambdas.api_handler.handler',
      code: backendCode,
      timeout: cdk.Duration.seconds(30),
      memorySize: 512,
      environment: commonEnv,
    });

    const schedulerFn = new lambda.Function(this, 'DailySchedulerLambda', {
      runtime: lambda.Runtime.PYTHON_3_12,
      handler: 'lambdas.daily_scheduler.handler',
      code: backendCode,
      timeout: cdk.Duration.seconds(60),
      memorySize: 512,
      environment: commonEnv,
    });

    for (const fn of [apiFn, schedulerFn]) {
      usersTable.grantReadWriteData(fn);
      readingsTable.grantReadWriteData(fn);
      tariffsTable.grantReadWriteData(fn);
      alertsTopic.grantPublish(fn);
    }

    photosBucket.grantReadWrite(apiFn);

    apiFn.addToRolePolicy(
      new iam.PolicyStatement({
        actions: ['sns:Subscribe'],
        resources: [alertsTopic.topicArn],
      }),
    );

    apiFn.addToRolePolicy(
      new iam.PolicyStatement({
        actions: ['rekognition:DetectText'],
        resources: ['*'],
      }),
    );

    apiFn.addToRolePolicy(
      new iam.PolicyStatement({
        actions: ['bedrock:InvokeModel'],
        resources: [
          'arn:aws:bedrock:*::foundation-model/*',
          `arn:aws:bedrock:${this.region}:${this.account}:inference-profile/*`,
        ],
      }),
    );

    const httpApi = new apigwv2.HttpApi(this, 'MeterMitraHttpApi', {
      apiName: 'MeterMitraApi',
      corsPreflight: {
        allowHeaders: ['Content-Type', 'Authorization'],
        allowMethods: [
          apigwv2.CorsHttpMethod.GET,
          apigwv2.CorsHttpMethod.POST,
          apigwv2.CorsHttpMethod.OPTIONS,
        ],
        allowOrigins: ['*'],
      },
    });

    const apiIntegration = new apigwv2Integrations.HttpLambdaIntegration(
      'ApiLambdaIntegration',
      apiFn,
    );

    httpApi.addRoutes({
      path: '/{proxy+}',
      methods: [apigwv2.HttpMethod.GET, apigwv2.HttpMethod.POST],
      integration: apiIntegration,
    });

    // Run daily at 8:00 PM IST (14:30 UTC).
    new events.Rule(this, 'DailySlabCheckRule', {
      schedule: events.Schedule.cron({ minute: '30', hour: '14' }),
      targets: [new targets.LambdaFunction(schedulerFn)],
    });

    new cdk.CfnOutput(this, 'ApiEndpoint', { value: httpApi.apiEndpoint });
    new cdk.CfnOutput(this, 'PhotosBucketName', { value: photosBucket.bucketName });
    new cdk.CfnOutput(this, 'AlertsTopicArn', { value: alertsTopic.topicArn });
    new cdk.CfnOutput(this, 'UsersTableName', { value: usersTable.tableName });
    new cdk.CfnOutput(this, 'ReadingsTableName', { value: readingsTable.tableName });
    new cdk.CfnOutput(this, 'TariffsTableName', { value: tariffsTable.tableName });
  }
}
