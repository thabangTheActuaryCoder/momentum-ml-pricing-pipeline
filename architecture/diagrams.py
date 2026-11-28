"""
Architecture diagrams using the `diagrams` library.

Install:  pip install diagrams
Run:      python architecture/diagrams.py

Produces two PNG files in architecture/:
  1. batch_pipeline.png   — weekly Friday pricing pipeline
  2. realtime_quote.png   — on-demand broker quote extension
"""

try:
    from diagrams import Cluster, Diagram, Edge
    from diagrams.aws.compute import Glue, Lambda
    from diagrams.aws.integration import StepFunctions, Eventbridge, SNS
    from diagrams.aws.network import APIGateway
    from diagrams.aws.storage import S3
    from diagrams.onprem.client import User

    # --- Diagram 1: Weekly Batch Pipeline ---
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

        scheduler >> Edge(label="triggers") >> sfn
        sfn >> Edge(label="starts job") >> glue
        glue >> Edge(label="reads", style="dashed") >> s3_input
        glue >> Edge(label="writes prices") >> s3_output
        glue >> Edge(label="writes errors") >> s3_errors
        sfn >> Edge(label="reads manifest", style="dashed") >> s3_output
        sfn >> Edge(label="alerts") >> sns
        sns >> Edge(label="email") >> underwriter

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

    print("Diagrams generated in architecture/")

except ImportError:
    print("The 'diagrams' package is not installed.")
    print("Install with: pip install diagrams")
    print("")
    print("Alternatively, see the ASCII diagrams in README.md")
