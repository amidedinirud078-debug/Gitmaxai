plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

android {
    namespace = "app.siteviewer"
    compileSdk = 34

    defaultConfig {
        applicationId = "app.siteviewer"
        minSdk = 23
        targetSdk = 34
        versionCode = (project.findProperty("APP_VERSION_CODE") as String? ?: "1").toInt()
        versionName = project.findProperty("APP_VERSION_NAME") as String? ?: "1.0.0"
        buildConfigField(
            "String",
            "BACKEND_URL",
            "\"${project.findProperty("BACKEND_URL") ?: "https://site-viewer-api.onrender.com"}\"",
        )
    }

    buildFeatures {
        buildConfig = true
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    kotlinOptions {
        jvmTarget = "17"
    }

    buildTypes {
        release {
            isMinifyEnabled = false
        }
    }
}

dependencies {
    implementation("androidx.core:core-ktx:1.13.1")
    implementation("androidx.webkit:webkit:1.11.0")
}
