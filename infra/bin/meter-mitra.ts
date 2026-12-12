#!/usr/bin/env node
import * as cdk from 'aws-cdk-lib';
import { MeterMitraStack } from '../lib/meter-mitra-stack';

const app = new cdk.App();

new MeterMitraStack(app, 'MeterMitraStack', {
  env: {
    account: process.env.CDK_DEFAULT_ACCOUNT,
    region: process.env.CDK_DEFAULT_REGION || 'ap-south-1',
  },
});
