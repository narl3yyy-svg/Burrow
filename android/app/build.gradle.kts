plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

// One version for the desktop and Android apps: burrow/__init__.py.
val burrowVersion: String = Regex("__version__ = \"([^\"]+)\"")
    .find(rootProject.file("../burrow/__init__.py").readText())
    ?.groupValues?.get(1) ?: error("No __version__ in burrow/__init__.py")
val burrowVersionCode: Int = burrowVersion.split(".").map { it.toInt() }
    .let { (major, minor, patch) -> major * 10000 + minor * 100 + patch }

base {
    archivesName.set("Burrow-$burrowVersion")
}

android {
    namespace = "io.github.narl3yyy_svg.burrow"
    compileSdk = 34

    defaultConfig {
        applicationId = "io.github.narl3yyy_svg.burrow"
        minSdk = 26
        targetSdk = 34
        versionCode = burrowVersionCode
        versionName = burrowVersion
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
    }

    // Release key: every APK is signed with the same key, so a new version
    // installs over the old one. The key never goes into the repository: it
    // comes from the environment (GitHub Actions secrets, or a local file).
    //   BURROW_KEYSTORE           path to the .jks file
    //   BURROW_KEYSTORE_PASSWORD  its password (store and key)
    //   BURROW_KEY_ALIAS          key alias (default "burrow")
    val releaseKeystore = System.getenv("BURROW_KEYSTORE")?.takeIf { it.isNotBlank() }?.let { file(it) }
    signingConfigs {
        if (releaseKeystore != null) {
            create("burrow") {
                storeFile = releaseKeystore
                storePassword = System.getenv("BURROW_KEYSTORE_PASSWORD")
                keyAlias = System.getenv("BURROW_KEY_ALIAS")?.takeIf { it.isNotBlank() } ?: "burrow"
                keyPassword = System.getenv("BURROW_KEYSTORE_PASSWORD")
            }
        }
    }

    buildTypes {
        release {
            if (releaseKeystore != null) {
                signingConfig = signingConfigs.getByName("burrow")
            }
            isMinifyEnabled = false
        }
    }

    compileOptions {
        // The WireGuard library uses Java 8+ APIs that need desugaring.
        isCoreLibraryDesugaringEnabled = true
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions {
        jvmTarget = "17"
    }
    buildFeatures {
        compose = true
        buildConfig = true
    }
    composeOptions {
        kotlinCompilerExtensionVersion = "1.5.15"
    }
    packaging {
        resources.excludes += setOf("/META-INF/{AL2.0,LGPL2.1}")
    }
    lint {
        abortOnError = true
        checkReleaseBuilds = false
        // Pinned on purpose to the toolchain this project is built and tested with.
        disable += setOf("OldTargetApi", "GradleDependency", "NewerVersionAvailable", "AndroidGradlePluginVersion")
    }
    testOptions {
        unitTests.isReturnDefaultValues = true
    }
}

dependencies {
    coreLibraryDesugaring("com.android.tools:desugar_jdk_libs:2.0.4")

    // The official WireGuard library: wireguard-go and the VPN service.
    implementation("com.wireguard.android:tunnel:1.0.20230706")

    implementation("androidx.core:core-ktx:1.13.1")
    implementation("androidx.activity:activity-compose:1.9.0")
    implementation("androidx.lifecycle:lifecycle-runtime-compose:2.8.3")
    implementation("androidx.lifecycle:lifecycle-viewmodel-compose:2.8.3")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.8.1")
    implementation(platform("androidx.compose:compose-bom:2024.06.00"))
    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.material3:material3")

    testImplementation("junit:junit:4.13.2")

    androidTestImplementation("androidx.test:core:1.6.1")
    androidTestImplementation("androidx.test.ext:junit:1.2.1")
    androidTestImplementation("androidx.test:runner:1.6.1")
    androidTestImplementation("androidx.test:rules:1.6.1")
    androidTestImplementation(platform("androidx.compose:compose-bom:2024.06.00"))
    androidTestImplementation("androidx.compose.ui:ui-test-junit4")
    debugImplementation("androidx.compose.ui:ui-test-manifest")
}
