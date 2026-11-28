"""
Architecture diagrams using the `diagrams` library.

Install:  pip install diagrams
Run:      python architecture/diagrams.py

Produces three PNG files in architecture/:
  1. batch_pipeline.png   — weekly Friday pricing pipeline
  2. realtime_quote.png   — on-demand broker quote extension
  3. fabric_reporting.png — Fabric Lakehouse reporting layer
"""

try:
    from diagrams import Cluster, Diagram, Edge
    from diagrams.aws.compute import Glue, Lambda
    from diagrams.aws.integration import StepFunctions, Eventbridge, SNS
    from diagrams.aws.network import APIGateway
    from diagrams.aws.storage import S3
    from diagrams.azure.analytics import Databricks
    from diagrams.azure.database import DataLake
    from diagrams.onprem.analytics import PowerBI
    from diagrams.onprem.client import User

    # --- Diagram 1: Weekly Batch Pipeline + Fabric ---
    with Diagram(
        "Weekly Group Pricing Pipeline",
        filename="architecture/batch_pipeline",
        show=False,
        direction="LR",
    ):
        scheduler = Eventbridge("EventBridge\nScheduler\n(Fri 06:00 SAST)")
        sfn = StepFunctions("Step Functions\nOrchestrator")

        with Cluster("S3: momentum-group-pricing"):
            s3_input = S3("input/\npolices & rates")
            s3_output = S3("output/\nprices & manifest")
            s3_errors = S3("output/\nerrors")

        glue = Glue("Glue Python Shell\npricing.py")
        sns = SNS("SNS\npricing-alerts")
        underwriter = User("Underwriter\n(email)")

        with Cluster("Microsoft Fabric"):
            fabric_pipe = Databricks("Data Pipeline\nS3 → Lakehouse")
            lakehouse = DataLake("Lakehouse\nDelta tables")
            pbi = PowerBI("Power BI\nDashboard")

        scheduler >> Edge(label="triggers") >> sfn
        sfn >> Edge(label="starts job") >> glue
        glue >> Edge(label="reads", style="dashed") >> s3_input
        glue >> Edge(label="writes prices") >> s3_output
        glue >> Edge(label="writes errors") >> s3_errors
        sfn >> Edge(label="reads manifest", style="dashed") >> s3_output
        sfn >> Edge(label="alerts") >> sns
        sns >> Edge(label="email") >> underwriter

        s3_output >> Edge(label="copies (Fri 07:00)") >> fabric_pipe
        fabric_pipe >> Edge(label="Delta write") >> lakehouse
        lakehouse >> Edge(label="Direct Lake") >> pbi

    # --- Diagram 2: Real-time Quote Extension ---
    with Diagram(
        "On-Demand Broker Quote",
        filename="architecture/realtime_quote",
        show=False,
        direction="LR",
    ):
        broker = User("Broker")
        apigw = APIGateway("API Gateway\n/quote")
        fn = Lambda("Lambda\npricing.py")
        s3_rates = S3("S3\nrate_table.csv")

        broker >> Edge(label="POST /quote") >> apigw
        apigw >> Edge(label="invoke") >> fn
        fn >> Edge(label="reads rates", style="dashed") >> s3_rates
        fn >> Edge(label="200 OK + premium") >> apigw
        apigw >> Edge(label="JSON response") >> broker

    # --- Diagram 3: Fabric Reporting Detail ---
    with Diagram(
        "Fabric Reporting Layer",
        filename="architecture/fabric_reporting",
        show=False,
        direction="LR",
    ):
        s3_src = S3("S3\noutput/prices\noutput/errors\noutput/manifests")

        with Cluster("Microsoft Fabric — Actuarial-Analytics Workspace"):
            pipeline = Databricks("Data Pipeline\nCopy Activity\n(S3 connector)")
            notebook = Databricks("Spark Notebook\ntransform_pricing_data")

            with Cluster("GroupPricing Lakehouse"):
                raw = DataLake("Files/raw/\n(Parquet)")
                tables = DataLake("Tables/\n(Delta)")

            sql_ep = Databricks("SQL Analytics\nEndpoint")
            sem_model = PowerBI("Semantic Model\nDirect Lake")
            dashboard = PowerBI("Power BI Report\nGroup Pricing\nWeekly Report")

        actuary = User("Actuary")
        mgmt = User("Management")

        s3_src >> Edge(label="S3 connector") >> pipeline
        pipeline >> Edge(label="Parquet") >> raw
        raw >> Edge(label="Spark transform") >> notebook
        notebook >> Edge(label="Delta write") >> tables
        tables >> Edge(label="auto-exposed") >> sql_ep
        sql_ep >> Edge(label="Direct Lake") >> sem_model
        sem_model >> Edge(label="visuals") >> dashboard
        dashboard >> Edge(label="views") >> actuary
        dashboard >> Edge(label="views") >> mgmt

    print("Diagrams generated in architecture/")

except ImportError:
    print("The 'diagrams' package is not installed.")
    print("Install with: pip install diagrams")
    print("")
    print("Alternatively, see the ASCII diagrams in README.md")
