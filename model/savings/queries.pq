// updated
let
    Source = Csv.Document(Web.Contents("https://raw.githubusercontent.com", [RelativePath = "rodrigosjournal/powerbi-portfolio-data/main/data/savings/updated.csv"]), [Delimiter = ",", Encoding = 65001]),
    Headers = Table.PromoteHeaders(Source, [PromoteAllScalars = true]),
    Typed = Table.TransformColumnTypes(Headers, {{"updated_dutch_time", type datetime}, {"data_until", type date}}, "en-US")
in
    Typed

// dim_month
let
    Source = Csv.Document(Web.Contents("https://raw.githubusercontent.com", [RelativePath = "rodrigosjournal/powerbi-portfolio-data/main/data/savings/months.csv"]), [Delimiter = ",", Encoding = 65001]),
    Headers = Table.PromoteHeaders(Source, [PromoteAllScalars = true]),
    Typed = Table.TransformColumnTypes(Headers, {{"month", type date}, {"year", Int64.Type}}, "en-US")
in
    Typed

// dim_product
let
    Source = Csv.Document(Web.Contents("https://raw.githubusercontent.com", [RelativePath = "rodrigosjournal/powerbi-portfolio-data/main/data/savings/products.csv"]), [Delimiter = ",", Encoding = 65001]),
    Headers = Table.PromoteHeaders(Source, [PromoteAllScalars = true]),
    Typed = Table.TransformColumnTypes(Headers, {{"product_no", Int64.Type}, {"product", type text}, {"product_group", type text}}, "en-US")
in
    Typed

// dim_account
let
    Source = Csv.Document(Web.Contents("https://raw.githubusercontent.com", [RelativePath = "rodrigosjournal/powerbi-portfolio-data/main/data/savings/accounts.csv"]), [Delimiter = ",", Encoding = 65001]),
    Headers = Table.PromoteHeaders(Source, [PromoteAllScalars = true]),
    Typed = Table.TransformColumnTypes(Headers, {{"account_no", Int64.Type}, {"account", type text}}, "en-US")
in
    Typed

// fact_price
let
    Source = Csv.Document(Web.Contents("https://raw.githubusercontent.com", [RelativePath = "rodrigosjournal/powerbi-portfolio-data/main/data/savings/prices.csv"]), [Delimiter = ",", Encoding = 65001]),
    Headers = Table.PromoteHeaders(Source, [PromoteAllScalars = true]),
    Typed = Table.TransformColumnTypes(Headers, {{"month", type date}, {"product_no", Int64.Type}, {"cpi", type number}}, "en-US")
in
    Typed

// fact_interest
let
    Source = Csv.Document(Web.Contents("https://raw.githubusercontent.com", [RelativePath = "rodrigosjournal/powerbi-portfolio-data/main/data/savings/interest.csv"]), [Delimiter = ",", Encoding = 65001]),
    Headers = Table.PromoteHeaders(Source, [PromoteAllScalars = true]),
    Typed = Table.TransformColumnTypes(Headers, {{"month", type date}, {"account_no", Int64.Type}, {"rate", type number}, {"growth", type number}}, "en-US")
in
    Typed

// fact_ecb
let
    Source = Csv.Document(Web.Contents("https://raw.githubusercontent.com", [RelativePath = "rodrigosjournal/powerbi-portfolio-data/main/data/savings/ecb.csv"]), [Delimiter = ",", Encoding = 65001]),
    Headers = Table.PromoteHeaders(Source, [PromoteAllScalars = true]),
    Typed = Table.TransformColumnTypes(Headers, {{"month", type date}, {"ecb_rate", type number}, {"savings_million", type number}}, "en-US")
in
    Typed
