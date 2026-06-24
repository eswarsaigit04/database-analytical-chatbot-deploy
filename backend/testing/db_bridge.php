<?php
// db_bridge.php
// Put this file on your InfinityFree hosted site (e.g., inside htdocs)
// It acts as a bridge to allow remote dataset pushes.

header('Content-Type: application/json');

// Security key matching your password to prevent unauthorized access
$security_key = "r0AWD2HbRr6d"; 

$headers = getallheaders();
// Support case-insensitive header checking
$auth_key = '';
foreach ($headers as $name => $value) {
    if (strtolower($name) === 'x-bridge-key') {
        $auth_key = $value;
        break;
    }
}

if ($auth_key !== $security_key) {
    http_response_code(403);
    echo json_encode(["success" => false, "error" => "Unauthorized bridge access."]);
    exit;
}

$input = file_get_contents('php://input');
$data = json_decode($input, true);

if (!$data || !isset($data['action'])) {
    http_response_code(400);
    echo json_encode(["success" => false, "error" => "Invalid payload."]);
    exit;
}

$host = "sql313.infinityfree.com";
$dbname = "if0_39683303_testuser1";
$username = "if0_39683303";
$password = "r0AWD2HbRr6d";

try {
    $pdo = new PDO("mysql:host=$host;dbname=$dbname;charset=utf8mb4", $username, $password);
    $pdo->setAttribute(PDO::ATTR_ERRMODE, PDO::ERRMODE_EXCEPTION);
} catch (PDOException $e) {
    http_response_code(500);
    echo json_encode(["success" => false, "error" => "DB connection failed: " . $e->getMessage()]);
    exit;
}

if ($data['action'] === 'create_table') {
    try {
        $sql = "CREATE TABLE IF NOT EXISTS hybrid_manufacturing (
            Job_ID VARCHAR(50),
            Machine_ID VARCHAR(50),
            Operation_Type VARCHAR(50),
            Material_Used DOUBLE,
            Processing_Time INT,
            Energy_Consumption DOUBLE,
            Machine_Availability INT,
            Scheduled_Start DATETIME,
            Scheduled_End DATETIME,
            Actual_Start DATETIME NULL,
            Actual_End DATETIME NULL,
            Job_Status VARCHAR(50),
            Optimization_Category VARCHAR(50)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;";
        
        $pdo->exec($sql);
        echo json_encode(["success" => true, "message" => "Table checked/created successfully."]);
    } catch (PDOException $e) {
        http_response_code(500);
        echo json_encode(["success" => false, "error" => $e->getMessage()]);
    }
} elseif ($data['action'] === 'insert_data') {
    if (!isset($data['rows']) || !is_array($data['rows'])) {
        http_response_code(400);
        echo json_encode(["success" => false, "error" => "Missing rows."]);
        exit;
    }
    
    try {
        $pdo->beginTransaction();
        
        $sql = "INSERT INTO hybrid_manufacturing (
            Job_ID, Machine_ID, Operation_Type, Material_Used, Processing_Time, 
            Energy_Consumption, Machine_Availability, Scheduled_Start, Scheduled_End, 
            Actual_Start, Actual_End, Job_Status, Optimization_Category
        ) VALUES (
            ?, ?, ?, ?, ?, 
            ?, ?, ?, ?, 
            ?, ?, ?, ?
        )";
        
        $stmt = $pdo->prepare($sql);
        
        foreach ($data['rows'] as $row) {
            $stmt->execute([
                isset($row['Job_ID']) ? $row['Job_ID'] : null,
                isset($row['Machine_ID']) ? $row['Machine_ID'] : null,
                isset($row['Operation_Type']) ? $row['Operation_Type'] : null,
                isset($row['Material_Used']) ? $row['Material_Used'] : null,
                isset($row['Processing_Time']) ? $row['Processing_Time'] : null,
                isset($row['Energy_Consumption']) ? $row['Energy_Consumption'] : null,
                isset($row['Machine_Availability']) ? $row['Machine_Availability'] : null,
                isset($row['Scheduled_Start']) ? $row['Scheduled_Start'] : null,
                isset($row['Scheduled_End']) ? $row['Scheduled_End'] : null,
                isset($row['Actual_Start']) ? $row['Actual_Start'] : null,
                isset($row['Actual_End']) ? $row['Actual_End'] : null,
                isset($row['Job_Status']) ? $row['Job_Status'] : null,
                isset($row['Optimization_Category']) ? $row['Optimization_Category'] : null
            ]);
        }
        
        $pdo->commit();
        echo json_encode(["success" => true, "inserted" => count($data['rows'])]);
    } catch (PDOException $e) {
        $pdo->rollBack();
        http_response_code(500);
        echo json_encode(["success" => false, "error" => $e->getMessage()]);
    }
}
?>
